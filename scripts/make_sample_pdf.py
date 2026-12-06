"""Write toys/pdf-annotate/sample.pdf: two pages of petiole anatomy notes (needs reportlab)."""

from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

OUT = Path(__file__).parents[1] / "toys" / "pdf-annotate" / "sample.pdf"

PAGES = [
    (
        "Petiole anatomy: notes for annotators",
        [
            "The petiole joins the leaf blade to the stem. In grapevine it carries a ring of collateral "
            "vascular bundles, each with phloem toward the outside and xylem toward the centre, separated "
            "by a thin cambium.",
            "A cap of sclerenchyma fibers sits outside the phloem of most bundles. Between the bundles, the "
            "cortex is parenchyma with scattered idioblasts holding raphides or druses of calcium oxalate.",
            "Under the epidermis lies a band of collenchyma, thicker at the ridges. Trichomes are sparse "
            "on the abaxial side.",
        ],
    ),
    (
        "Micro-CT appearance",
        [
            "In micro-CT the xylem vessels are the largest open lumens and read as dark, round voids. "
            "Tyloses block some vessels in older petioles and fill the lumen with grey material.",
            "The pith at the centre is large-celled parenchyma with thin walls. Druses are bright, "
            "star-shaped and small; raphide bundles are bright and needle-like.",
            "Ring artifacts and cracks from drying are not anatomy and should be labelled as artifacts.",
        ],
    ),
]


def main() -> None:
    styles = getSampleStyleSheet()
    story = []
    for k, (title, paras) in enumerate(PAGES):
        if k:
            story.append(PageBreak())
        story.append(Paragraph(title, styles["Heading1"]))
        for p in paras:
            story += [Paragraph(p, styles["BodyText"]), Spacer(1, 8)]
    SimpleDocTemplate(str(OUT), pagesize=letter, title="Petiole anatomy notes").build(story)
    print(OUT)


if __name__ == "__main__":
    main()
