from tracker.fetch import Fetcher


class FakeFetcher(Fetcher):
    """Serves pages from a dict instead of the network. Missing URLs return 404; a value of an int is a status."""

    def __init__(self, pages: dict, robots: dict | None = None):
        super().__init__(default_delay=0, sleep=lambda s: self.sleeps.append(s))
        self.sleeps: list[float] = []
        self.pages = dict(pages)
        for host, body in (robots or {}).items():
            self.pages[host.rstrip("/") + "/robots.txt"] = body
        self.calls: list[str] = []

    def _get(self, url, timeout=30):
        self.calls.append(url)
        body = self.pages.get(url)
        if body is None:
            return 404, ""
        if isinstance(body, int):
            return body, ""
        if isinstance(body, list):  # a sequence of responses, one per request
            body = body.pop(0) if len(body) > 1 else body[0]
        if isinstance(body, Exception):
            raise body
        return 200, body
