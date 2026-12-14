"""Resolve open-access articles to their PDF, checking every redirect before requesting it."""

import re
from urllib.parse import urljoin, urlsplit, parse_qs

import httpx

from .pdf import MAX_BYTES, PDFError

SAMPLES = {
    "xtreme": "https://proceedings.mlr.press/v119/hu20b/hu20b-supp.pdf",
    "xlmr": "https://aclanthology.org/2020.acl-main.747.pdf",
    "bert": "https://aclanthology.org/N19-1423.pdf",
}
HOSTS = {
    "arxiv.org",
    "aclanthology.org",
    "proceedings.mlr.press",
    "openreview.net",
    "papers.nips.cc",
    "proceedings.neurips.cc",
    "openaccess.thecvf.com",
    "www.jmlr.org",
    "jmlr.org",
}
ARXIV_ID = re.compile(r"(?:arXiv:)?(\d{4}\.\d{4,5}(?:v\d+)?)", re.I)


class FetchError(PDFError):
    """The publisher could not serve a requested PDF."""


def pdf_url(address: str) -> str:
    address = address.strip()

    if match := ARXIV_ID.fullmatch(address):
        return "https://arxiv.org/pdf/" + match[1]

    url = urlsplit(address)
    if url.scheme != "https" or url.netloc not in HOSTS or "\\" in address:
        raise PDFError("Use an HTTPS paper link from a supported publisher, or upload a PDF.")

    path = url.path.rstrip("/")
    if url.netloc == "arxiv.org":
        path = re.sub(r"^/(?:abs|html)/", "/pdf/", path)

        if re.fullmatch(r"/pdf/(?:\d{4}\.\d{4,5}|[\w.-]+/\d{7})(?:v\d+)?(?:\.pdf)?", path):
            return "https://arxiv.org" + path

    if url.netloc == "aclanthology.org" and re.fullmatch(r"/[\w.-]+", path) and not path.endswith(".pdf"):
        path += ".pdf"

    if url.netloc == "proceedings.mlr.press" and path.endswith(".html"):
        path = path[:-5] + "/" + path.rsplit("/", 1)[-1][:-5] + ".pdf"

    if url.netloc == "openreview.net" and path in {"/pdf", "/forum"}:
        article = parse_qs(url.query).get("id", [""])[0]
        if re.fullmatch(r"[\w-]+", article):
            return "https://openreview.net/pdf?id=" + article

    if path.lower().endswith(".pdf"):
        return f"https://{url.netloc}{path}"

    raise PDFError("Supply a direct PDF link, an arXiv identifier or an article page from ACL, PMLR or OpenReview.")


async def fetch_pdf(address: str, *, transport: httpx.AsyncBaseTransport | None = None) -> tuple[bytes, str]:
    url = pdf_url(address)
    headers = {"Accept": "application/pdf", "User-Agent": "ResearchAtlas/0.1 (academic paper reader)"}

    async with httpx.AsyncClient(headers=headers, timeout=30, transport=transport) as client:
        for _ in range(5):
            async with client.stream("GET", url) as response:
                if response.is_redirect:
                    url = pdf_url(urljoin(url, response.headers.get("location", "")))
                    continue

                response.raise_for_status()
                data = bytearray()

                async for chunk in response.aiter_bytes(65536):
                    data.extend(chunk)

                    if len(data) > MAX_BYTES:
                        raise PDFError("This PDF exceeds the 30 MiB limit.")

                if b"%PDF-" not in data[:1024]:
                    raise PDFError("The publisher returned a web page. Upload the PDF directly.")

                return bytes(data), url

    raise PDFError("The publisher redirected too many times.")
