"""Read a PDF as numbered passages and find quotes and numbers in it."""

import re
import subprocess
import xml.etree.ElementTree as ET

XHTML = "{http://www.w3.org/1999/xhtml}"
INDENT = range(5, 25)  # a first line shifted by this many points starts a new paragraph
SHORT = 100  # shorter pieces next to each other (table cells, headings) are merged


def normalise(text):
    """Ignore whitespace, hyphens, quote style and case, which PDF extraction changes."""
    text = re.sub(r"[‘’]", "'", re.sub(r"[“”]", '"', text))
    return re.sub(r"[\s\-­‐-―−]", "", text).lower()


def numbers(text):
    return re.findall(r"\d+(?:\.\d+)?", text)


class Paper:
    """One paper. Passage ids look like p3.2: second passage on PDF page 3."""

    def __init__(self, pdf, page_offset=0):
        self.pdf = str(pdf)
        self.page_offset = page_offset  # printed page number minus PDF page number
        self.passages = self._split_passages()
        # The layout version keeps the cells of a table row on one line.
        self.lines = [page.splitlines() for page in self._pdftotext("-layout").split("\f")[:-1]]

    def text_of(self, passage_ids):
        unknown = [i for i in passage_ids if i not in self.passages]
        if unknown or not passage_ids:
            raise ValueError(f"Give passage ids such as p3.2. Unknown: {unknown}")
        return "\n".join(self.passages[i] for i in passage_ids)

    def page_text(self, page):
        if not 1 <= page <= len(self.lines):
            raise ValueError(f"Page must be between 1 and {len(self.lines)}.")
        return "\n".join(self.lines[page - 1])

    def printed_pages(self, passage_ids):
        return sorted({int(i[1:].split(".")[0]) + self.page_offset for i in passage_ids})

    def page_image(self, page):
        """The page as PNG bytes."""
        self.page_text(page)  # raises an error if the page does not exist
        command = ["pdftoppm", "-f", str(page), "-l", str(page), "-r", "110", "-png", self.pdf]
        return subprocess.run(command, capture_output=True, check=True).stdout

    def search(self, query):
        """Passages that contain all the given words."""
        words = query.lower().split()
        return [
            i
            for i, text in self.passages.items()
            if words and all(w in text.lower() for w in words)
        ]

    def _pdftotext(self, option):
        command = ["pdftotext", option, self.pdf, "-"]
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout

    def _split_passages(self):
        xml = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", self._pdftotext("-bbox-layout"))
        passages = {}
        for number, page in enumerate(ET.fromstring(xml).iter(XHTML + "page"), 1):
            paragraphs = [p for block in page.iter(XHTML + "block") for p in split_block(block)]
            for i, passage in enumerate(merge_short(paragraphs), 1):
                passages[f"p{number}.{i}"] = passage
        return passages


def split_block(block):
    """Split a text block into paragraphs wherever a line is indented."""
    lines = [
        (float(line.get("xMin")), " ".join(word.text or "" for word in line.iter(XHTML + "word")))
        for line in block.iter(XHTML + "line")
    ]
    left = min(x for x, _ in lines)
    paragraphs, previous_indented = [], False
    for x, text in lines:
        indented = int(x - left) in INDENT
        if not paragraphs or (indented and not previous_indented):
            paragraphs.append(text)
        else:
            paragraphs[-1] += "\n" + text
        previous_indented = indented
    return paragraphs


def merge_short(paragraphs):
    groups = []
    for paragraph in paragraphs:
        if groups and len(paragraph) < SHORT and len(groups[-1][-1]) < SHORT:
            groups[-1].append(paragraph)
        else:
            groups.append([paragraph])
    return ["\n".join(group) for group in groups]
