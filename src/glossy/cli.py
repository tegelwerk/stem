"""Command line: ``glossy serve`` and ``glossy dev-cert``."""

from __future__ import annotations

import argparse
import ipaddress
import socket
import subprocess
import sys
from pathlib import Path


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    from glossy.api.app import create_app
    from glossy.config import Settings
    from glossy.store import MemoryStore, Store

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
    settings = Settings(**overrides)  # type: ignore[arg-type]
    store: Store
    if args.memory:
        store = MemoryStore()
    else:
        from glossy.store import TiledStore

        try:
            store = TiledStore(settings.tiled_uri, settings.tiled_api_key, settings.tiled_root)
        except Exception as e:  # turn Tiled's traceback into one actionable line
            msg = str(e).splitlines()[0] if str(e) else type(e).__name__
            print(f"glossy: cannot use Tiled at {settings.tiled_uri}: {msg}", file=sys.stderr)
            print(
                "  set GLOSSY_TILED_URI / GLOSSY_TILED_API_KEY (or --tiled-uri / --tiled-api-key),"
                " start Tiled, or run with --memory",
                file=sys.stderr,
            )
            return 2
    app = create_app(settings, store=store)
    root = app.state.static_root
    where = f"{root}" if root else "not found (run from the repo or set GLOSSY_STATIC_ROOT)"
    scheme = "https" if args.cert else "http"
    tr = app.state.transcriber
    print(f"GLOSSY transcriber: {tr.name} ({tr.model})")
    tp = app.state.pipeline
    from glossy import calibration as _cal

    _, src = _cal.timing_params(tr.name, tr.model, settings.calibration or None)
    print(f"GLOSSY word timing: {src}" + ("" if tp.refine_onsets else " (refinement off)"))
    print(f"GLOSSY toys: {where}")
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
        "/CN=glossy-dev",
        "-addext",
        f"subjectAltName={san}",
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    print(f"wrote {out / 'cert.pem'} and {out / 'key.pem'} for {san}")
    return 0


def _bench(args: argparse.Namespace) -> int:
    from glossy.bench import run_bench

    res = run_bench(args.base, args.token, args.tts, args.quick)
    if args.json:
        Path(args.json).write_text(__import__("json").dumps(res, indent=2))
    return 0


def _calibrate(args: argparse.Namespace) -> int:
    from glossy.bench import calibrate

    calibrate(args.base, args.token, args.tts, args.quick, args.out, write=not args.dry_run)
    return 0


def _diagnose(args: argparse.Namespace) -> int:
    import json

    from glossy.diagnose import diagnose_session

    res = diagnose_session(args.base, args.token, args.session)
    if args.json:
        Path(args.json).write_text(json.dumps(res, indent=2))
    return 0


def _ontology(args: argparse.Namespace) -> int:
    import yaml

    from glossy import ontology as ont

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


def _latex(args: argparse.Namespace) -> int:
    import json as _json

    from glossy import latex as lx

    tex_dir = Path(args.tex_dir)
    pdf = Path(args.pdf) if args.pdf else None
    if args.action == "locate":
        point = (args.x, args.y) if args.x is not None and args.y is not None else None
        sp = lx.locate(tex_dir, args.quote, pdf=pdf, page=args.page, point=point)
        if not sp:
            print("not found")
            return 1
        print(f"{sp.file}:{sp.line_start}-{sp.line_end}  [{sp.method} {sp.score}]")
        print(sp.text)
        return 0
    anns = _json.loads(Path(args.annotations).read_text())
    anns = anns if isinstance(anns, list) else [anns]
    reqs = lx.requests_from_annotations(anns)
    complete = None
    if args.action == "edit":
        if args.mock:
            complete = lambda m: '{"edits": [], "note": "mock: no edit"}'  # noqa: E731
        else:
            if not args.model:
                print("give --model (a LiteLLM model name) or --mock")
                return 2
            complete = lx.litellm_complete(args.model)
    results: list[dict[str, object]] = []
    pending: dict[str, str] = {}
    for r in reqs:
        sp = lx.locate_request(
            tex_dir, r, pdf, read=lambda f: pending.get(f) or Path(f).read_text()
        )
        if not sp:
            what = r.quote[:60] if r.quote else f"{r.kind} {r.figure or ''} on p{r.page}"
            print(f"-- not found in the source: {what!r}")
            continue
        where = f"{Path(sp.file).name}:{sp.line_start}-{sp.line_end} [{sp.method} {sp.score}]"
        print(f"-- {r.instruction!r}\n   {where} {sp.text[:70]!r}")
        if complete is None:
            results.append({"request": r.instruction, "span": vars(sp)})
            continue
        src = pending.get(sp.file) or Path(sp.file).read_text()
        p = lx.propose(src, sp, r.instruction, complete, kind=r.kind, utterance=r.utterance)
        if p.error:
            print(f"   not applied: {p.error}")
        elif p.diff:
            print(p.diff)
            pending[sp.file] = p.new_source
        if p.note:
            print(f"   note: {p.note}")
        results.append(lx.as_dict(p))
    if args.out:
        Path(args.out).write_text(_json.dumps(results, indent=1, default=str))
    if args.action == "edit" and args.apply:
        for f, new in pending.items():
            Path(f).write_text(new)
            print(f"wrote {f}")
    elif args.action == "edit" and pending:
        print("(review the diffs; rerun with --apply to write them)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="glossy")
    sub = parser.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="run the GLOSSY API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8443)
    s.add_argument("--cert", help="TLS certificate (PEM)")
    s.add_argument("--key", help="TLS private key (PEM)")
    s.add_argument("--memory", action="store_true", help="in-memory store instead of Tiled")
    s.add_argument("--tiled-uri", help="Tiled server (default: GLOSSY_TILED_URI or :8001)")
    s.add_argument("--tiled-api-key", help="Tiled API key (default: GLOSSY_TILED_API_KEY)")
    s.add_argument("--mock", action="store_true", help="enable mock clock and /mock endpoints")
    s.add_argument("--mock-clock", help="e.g. offset_ms=250,drift_ppm=100,jitter_ms=5")
    s.add_argument(
        "--transcriber",
        help="mock, faster-whisper or mlx-whisper (default: best installed, else mock)",
    )
    s.add_argument("--model", help="Whisper model name or path")
    s.add_argument("--log-level", default="info")
    s.set_defaults(func=_serve)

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
            b.add_argument("--out", help="calibration file (default ~/.glossy/calibration.json)")
            b.add_argument("--dry-run", action="store_true", help="report, do not save")
        b.set_defaults(func=fn)

    o = sub.add_parser("ontology", help="check an ontology file, show its prompt, or match text")
    o.add_argument("action", choices=["validate", "prompt", "match"])
    o.add_argument("file", help="ontology YAML file")
    o.add_argument("text", nargs="?", default="", help="text to match (for 'match')")
    o.set_defaults(func=_ontology)

    lt = sub.add_parser("latex", help="map PDF annotations to LaTeX source; propose LLM edits")
    lt.add_argument("action", choices=["locate", "spans", "edit"])
    lt.add_argument("tex_dir", help="folder with the .tex sources")
    lt.add_argument("--pdf", help="compiled PDF (built with -synctex=1)")
    lt.add_argument(
        "--annotations", help="Web Annotation JSON exported by the pdf toy (spans, edit)"
    )
    lt.add_argument("--quote", default="", help="text to find (locate)")
    lt.add_argument("--page", type=int)
    lt.add_argument("--x", type=float, help="PDF points from the left (locate)")
    lt.add_argument("--y", type=float, help="PDF points from the top (locate)")
    lt.add_argument("--model", help="LiteLLM model name (edit)")
    lt.add_argument("--mock", action="store_true", help="no LLM: show spans and an empty proposal")
    lt.add_argument("--apply", action="store_true", help="write the proposed edits")
    lt.add_argument("--out", help="write results as JSON")
    lt.set_defaults(func=_latex)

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
