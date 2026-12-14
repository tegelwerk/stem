"""Command line: ``stem serve`` and ``stem dev-cert``."""

from __future__ import annotations

import argparse
import ipaddress
import socket
import subprocess
import sys
from pathlib import Path


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    from tegel_stem.api.app import create_app
    from tegel_stem.config import Settings
    from tegel_stem.store import MemoryStore, Store

    overrides: dict[str, object] = {}
    if args.mock:
        overrides["mock"] = True
    if args.mock_clock:
        overrides["mock_clock"] = args.mock_clock
    if args.transcriber:
        overrides["transcriber"] = args.transcriber
    if args.model:
        overrides["whisper_model"] = args.model
    if args.tiled_uri:
        overrides["tiled_uri"] = args.tiled_uri
    if args.tiled_api_key:
        overrides["tiled_api_key"] = args.tiled_api_key
    if args.record:
        overrides["record_dir"] = args.record
    settings = Settings(**overrides)  # type: ignore[arg-type]
    store: Store
    if args.memory:
        store = MemoryStore()
    else:
        from tegel_stem.store import TiledStore

        try:
            store = TiledStore(settings.tiled_uri, settings.tiled_api_key, settings.tiled_root)
        except Exception as e:  # turn Tiled's traceback into one actionable line
            msg = str(e).splitlines()[0] if str(e) else type(e).__name__
            print(f"stem: cannot use Tiled at {settings.tiled_uri}: {msg}", file=sys.stderr)
            print(
                "  set STEM_TILED_URI / STEM_TILED_API_KEY (or --tiled-uri / --tiled-api-key),"
                " start Tiled, or run with --memory",
                file=sys.stderr,
            )
            return 2
    app = create_app(settings, store=store)
    root = app.state.static_root
    where = f"{root}" if root else "not found (run from the repo or set STEM_STATIC_ROOT)"
    scheme = "https" if args.cert else "http"
    tr = app.state.transcriber
    print(f"stem transcriber: {tr.name} ({tr.model})")
    tp = app.state.pipeline
    from tegel_stem import calibration as _cal

    _, src = _cal.timing_params(tr.name, tr.model, settings.calibration or None)
    print(f"stem word timing: {src}" + ("" if tp.refine_onsets else " (refinement off)"))
    print(f"stem toys: {where}")
    if root:
        print(f"open {scheme}://{args.host}:{args.port}/")
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        ssl_certfile=args.cert,
        ssl_keyfile=args.key,
        log_level=args.log_level,
    )
    return 0


def _dev_cert(args: argparse.Namespace) -> int:
    """Self-signed certificate for local HTTPS (browsers need it for the microphone).

    mkcert gives certificates your devices trust without warnings and is preferred
    when available; this command is a fallback using openssl.
    """
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    names = {"localhost", socket.gethostname(), *args.name}
    ips = {"127.0.0.1", *args.ip}
    san = ",".join([f"DNS:{n}" for n in sorted(names)] + [f"IP:{i}" for i in sorted(ips)])
    for ip in ips:
        ipaddress.ip_address(ip)
    cmd = [
        "openssl",
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-days",
        "365",
        "-keyout",
        str(out / "key.pem"),
        "-out",
        str(out / "cert.pem"),
        "-subj",
        "/CN=stem-dev",
        "-addext",
        f"subjectAltName={san}",
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    print(f"wrote {out / 'cert.pem'} and {out / 'key.pem'} for {san}")
    return 0


def _bench(args: argparse.Namespace) -> int:
    from tegel_stem.bench import run_bench

    res = run_bench(args.base, args.token, args.tts, args.quick)
    if args.json:
        Path(args.json).write_text(__import__("json").dumps(res, indent=2))
    return 0


def _calibrate(args: argparse.Namespace) -> int:
    from tegel_stem.bench import calibrate

    calibrate(args.base, args.token, args.tts, args.quick, args.out, write=not args.dry_run)
    return 0


def _diagnose(args: argparse.Namespace) -> int:
    import json

    from tegel_stem.diagnose import diagnose_session

    res = diagnose_session(args.base, args.token, args.session)
    if args.json:
        Path(args.json).write_text(json.dumps(res, indent=2))
    return 0


def _ontology(args: argparse.Namespace) -> int:
    import yaml

    from tegel_stem import ontology as ont

    if args.action == "validate":
        errs = ont.validate(yaml.safe_load(Path(args.file).read_text()))
        if errs:
            for e in errs:
                print(f"  {e}")
            print(f"{args.file}: {len(errs)} problem(s)")
            return 1
        o = ont.load(args.file)
        xref = sum(1 for t in o.terms.values() if t.xref)
        core = sum(1 for t in o.terms.values() if t.core)
        print(f"{o.key}: {len(o.terms)} terms ({xref} cross-referenced, {core} core), OK")
        return 0
    o = ont.load(args.file)
    if args.action == "prompt":
        print(ont.transcription_prompt(o))
    elif args.action == "match":
        for m in ont.find_terms(o, args.text):
            t = o.terms[m.term]
            print(f"{m.form!r:28s} -> {t.label} ({t.xref or 'local'})  [{m.method} {m.score:.2f}]")
    return 0


def _conform(args: argparse.Namespace) -> int:
    import json
    from pathlib import Path

    from tegel_stem.conformance import check_recording

    lines = [json.loads(x) for x in Path(args.recording).read_text().splitlines() if x.strip()]
    rep = check_recording(lines, args.session)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        c = rep["counts"]
        print(
            f"level {rep['level']}  worst {rep['worst_px']} px  "
            f"({c['layers']} layers, {c['views']} view states, {c['located']} located, "
            f"{c['annotations']} annotations)"
        )
        for f in rep["findings"]:
            print(f"  {f['where']}: {f['kind']}: {f['message']}")
    return 0 if rep["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="stem")
    sub = parser.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="run the stem API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8443)
    s.add_argument("--cert", help="TLS certificate (PEM)")
    s.add_argument("--key", help="TLS private key (PEM)")
    s.add_argument("--memory", action="store_true", help="in-memory store instead of Tiled")
    s.add_argument("--tiled-uri", help="Tiled server (default: STEM_TILED_URI or :8001)")
    s.add_argument("--tiled-api-key", help="Tiled API key (default: STEM_TILED_API_KEY)")
    s.add_argument("--mock", action="store_true", help="enable mock clock and /mock endpoints")
    s.add_argument("--mock-clock", help="e.g. offset_ms=250,drift_ppm=100,jitter_ms=5")
    s.add_argument(
        "--record", help="write requests and stream messages to DIR as JSON lines (fixtures)"
    )
    s.add_argument(
        "--transcriber",
        help="mock, faster-whisper or mlx-whisper (default: best installed, else mock)",
    )
    s.add_argument("--model", help="Whisper model name or path")
    s.add_argument("--log-level", default="info")
    s.set_defaults(func=_serve)

    k = sub.add_parser(
        "conform", help="check a recording's view states and loci against its declared layers"
    )
    k.add_argument("recording", help="a stem recording (stem serve --record DIR)")
    k.add_argument("--session", help="session ID (default: the first in the file)")
    k.add_argument("--json", action="store_true", help="print the full report as JSON")
    k.set_defaults(func=_conform)

    c = sub.add_parser("dev-cert", help="make a self-signed certificate for local HTTPS")
    c.add_argument("--out", default="certs")
    c.add_argument("--name", action="append", default=[], help="extra DNS name")
    c.add_argument("--ip", action="append", default=[], help="extra IP address")
    c.set_defaults(func=_dev_cert)

    for name, fn, helptext in (
        ("bench", _bench, "measure Phase 1 criteria against a running server"),
        ("calibrate", _calibrate, "fit word-timing parameters for this machine's transcriber"),
    ):
        b = sub.add_parser(name, help=helptext)
        b.add_argument("--base", default="http://127.0.0.1:8443")
        b.add_argument("--token", default="dev")
        b.add_argument("--tts", choices=["say", "espeak", "mock"], help="speech synthesiser")
        b.add_argument("--quick", action="store_true", help="fewer clips")
        if name == "bench":
            b.add_argument("--json", help="also write results to this file")
        else:
            b.add_argument("--out", help="calibration file (default ~/.stem/calibration.json)")
            b.add_argument("--dry-run", action="store_true", help="report, do not save")
        b.set_defaults(func=fn)

    o = sub.add_parser("ontology", help="check an ontology file, show its prompt, or match text")
    o.add_argument("action", choices=["validate", "prompt", "match"])
    o.add_argument("file", help="ontology YAML file")
    o.add_argument("text", nargs="?", default="", help="text to match (for 'match')")
    o.set_defaults(func=_ontology)

    d = sub.add_parser("diagnose", help="explain grounding misses in a guided or scripted test")
    d.add_argument("--base", default="http://127.0.0.1:8443")
    d.add_argument("--token", default="dev")
    d.add_argument("--session", default="latest", help="session id (default: the newest)")
    d.add_argument("--json", help="also write findings to this file")
    d.set_defaults(func=_diagnose)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
