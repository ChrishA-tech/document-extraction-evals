"""Tiny labelled test-only fixtures.

These check parsing and scoring logic only. No number in the README
comes from them; every reported metric comes from live fetched PDFs.
"""

ATOM_FIXTURE = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"
      xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2601.00001v2</id>
    <title>Test Fixture Title For Parsing</title>
    <summary>A short test fixture summary with several words in it.</summary>
    <published>2026-01-01T00:00:00Z</published>
    <updated>2026-01-02T00:00:00Z</updated>
    <link href="https://arxiv.org/abs/2601.00001v2" rel="alternate"/>
    <link href="https://arxiv.org/pdf/2601.00001v2" rel="related"
          type="application/pdf" title="pdf"/>
    <category term="cs.CV"/>
    <arxiv:primary_category term="cs.CV"/>
    <arxiv:comment>9 pages</arxiv:comment>
    <author><name>Jane Example</name></author>
    <author><name>John Sample</name></author>
  </entry>
</feed>
"""


def minimal_pdf(lines):
    """Build a tiny one-page PDF with the given text lines, test only."""
    content_lines = ["BT /F1 14 Tf 72 720 Td"]
    for index, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if index:
            content_lines.append("0 -20 Td")
        content_lines.append(f"({escaped}) Tj")
    content_lines.append("ET")
    stream = "\n".join(content_lines).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
        + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)
