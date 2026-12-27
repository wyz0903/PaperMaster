"""Fetch public research records and files without changing system proxy settings."""
import http.client
import ipaddress
import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener, getproxies


def public_host(url):
    parsed = urlsplit(url)
    host = (parsed.hostname or "").rstrip(".").lower()
    if (parsed.scheme != "https" or not host or parsed.username is not None or parsed.port not in (None, 443)
            or "\\" in url or "%" in host or "." not in host or host.endswith((".local", ".localhost"))):
        raise ValueError("Use a public HTTPS address without credentials.")
    if host == "ieee.org" or host.endswith(".ieee.org"):
        raise ValueError("Use an independently available copy for this IEEE article.")
    return host


def check_destination(url, stopped):
    host = public_host(url)
    if host in stopped:
        raise ValueError(f"Requests to {host} stopped after an access or rate limit response.")
    for *_, address in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(address[0])
        if not ip.is_global or ip.is_multicast:
            raise ValueError("The address resolves to a non-public network.")


class PublicRedirect(HTTPRedirectHandler):
    def __init__(self, stopped):
        self.stopped = stopped

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_destination(newurl, self.stopped)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_bytes(url, *, stopped=None, limit=8 * 1024 * 1024):
    """Use the configured proxy only after a transport failure. Check every redirect."""
    if stopped is None:
        stopped = set()
    request = Request(url, headers={"User-Agent": "PaperMaster/1.8 (+https://github.com/wyz0903/PaperMaster)"})
    for direct in (True, False):
        try:
            check_destination(url, stopped)
            opener = build_opener(ProxyHandler({} if direct else getproxies()), PublicRedirect(stopped))
            with opener.open(request, timeout=15) as response:
                size = response.headers.get("Content-Length")
                if size and int(size) > limit:
                    raise ValueError("The response exceeds the file size limit.")
                data = response.read(limit + 1)
                if len(data) > limit:
                    raise ValueError("The response exceeds the file size limit.")
                if size and len(data) != int(size):
                    raise http.client.IncompleteRead(data)
                return data
        except HTTPError as error:
            if error.code in (401, 403, 429):
                stopped.add(urlsplit(error.url).hostname)
            error.close()
            raise
        except (OSError, http.client.HTTPException) as error:
            cause = error.reason if isinstance(error, URLError) else error
            if isinstance(cause, ssl.SSLCertVerificationError):
                raise ValueError("The server certificate could not be verified.") from error
            if not direct or not getproxies().get("https"):
                raise OSError(f"Transfer from {urlsplit(url).hostname} failed ({type(cause).__name__}).") from error
