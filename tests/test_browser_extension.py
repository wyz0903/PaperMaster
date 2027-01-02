"""Exercise the browser extension on isolated pages with synthetic accounts."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

from browser import host, install


ROOT = Path(__file__).resolve().parents[1]
ARTICLE = "https://ieeexplore.ieee.org/document/123456/"
LOGIN = "https://oauth.zjut.edu.cn/cas/login"
FORM = """<form id="fm1" method="post" action="/cas/login">
<input type="text" id="username" name="username"><input type="password" id="ppassword" name="password">
<button id="dl">Sign in</button></form>"""


class HostTests(unittest.TestCase):
    def test_only_packaged_and_local_extensions_can_contact_host(self):
        for origin in (*install.ALLOWED_ORIGINS, "chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/"):
            with patch("sys.argv", ["PaperMasterBrowser", origin]), patch("sys.stdin.isatty", return_value=False), \
                    patch("sys.stdout.isatty", return_value=False), patch.object(host, "send") as send, \
                    patch.object(host, "receive", return_value={"type": "check"}):
                host.main()
                if origin in install.ALLOWED_ORIGINS:
                    send.assert_called_once_with({"status": "connected"})
                else:
                    send.assert_not_called()

    def test_account_only_for_supported_school_and_login_page(self):
        with patch.object(host.school_login, "account", return_value=("example", "fixture")) as account, \
                patch.object(host.find_papers, "access", return_value={}) as settings:
            self.assertEqual(host.respond({"type": "check"}), {"status": "connected"})
            self.assertEqual(host.respond({"type": "school", "url": LOGIN})["status"], "check_institution")
            settings.return_value = {"institution": host.school_login.INSTITUTION}
            for url in (ARTICLE, LOGIN + "?service=https://example.org", LOGIN.replace("https:", "http:")):
                self.assertEqual(host.respond({"type": "school", "url": url})["status"], "unsupported")
            account.assert_not_called()
            self.assertEqual(host.respond({"type": "school", "url": LOGIN})["status"], "ready")
            account.assert_called_once()

    def test_reject_unrelated_paths_and_incomplete_files(self):
        with tempfile.TemporaryDirectory() as temp, patch("papermaster.library.Library") as library:
            root = Path(temp) / "PaperMaster"
            root.mkdir()
            self.assertEqual(host.import_download(str(root / "unrelated.pdf"))["status"], "invalid_path")
            invalid = root / ("Paper-" + "a" * 36 + ".pdf")
            for data in (b"<html>Login</html>", b"%PDF-partial"):
                invalid.write_bytes(data)
                self.assertEqual(host.import_download(str(invalid))["status"], "invalid_file")
            library.assert_not_called()


@unittest.skipUnless(os.environ.get("PAPERMASTER_TEST_EXTENSION"), "Requires Playwright and Microsoft Edge")
class ExtensionTests(unittest.TestCase):
    def wait_for_reply(self, page, worker, expression, seconds=45):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if value := worker.evaluate(expression):
                return value
            page.wait_for_timeout(100)
        self.fail(f"Missing extension reply for {expression}. Pages: {[tab.url for tab in page.context.pages]}")

    def test_background_delivery_without_a_popup_or_tabs(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as temp, sync_playwright() as driver:
            folder = Path(temp)
            extension = folder / "extension"
            shutil.copytree(ROOT / "browser" / "extension", extension)
            worker = extension / "worker.js"
            fixture = """
                const sent = [], requests = [], schoolCalls = [];
                let deliver;
                chrome.runtime.sendNativeMessage = async (_, msg) => {
                  schoolCalls.push(msg.type);
                  return {status:'ready',account:'sample',password:'fixture'};
                };
                chrome.runtime.connectNative = () => ({
                  onMessage: {addListener: fn => deliver = fn},
                  onDisconnect: {addListener() {}},
                  postMessage: item => sent.push(item),
                });
                const returned = new Set();
                chrome.tabs.onUpdated.addListener((id, change, tab) => {
                  if (change.status === 'complete' && tab.url?.startsWith('https://'))
                    returned.add(new URL(tab.url).origin);
                });
                const extensionFetch = self.fetch.bind(self);
                self.fetch = async (url, options) => {
                  if (url.startsWith('chrome-extension:')) return extensionFetch(url);
                  requests.push([url, options.credentials, options.redirect, returned.has(new URL(url).origin)]);
                  if (!url.startsWith('https://ieeexplore.ieee.org/')) {
                    if (self.denied || !requests.at(-1)[3])
                      return new Response('Unavailable', {status: self.denied || 403});
                    return new Response(new Uint8Array([37,80,68,70]), {headers:{'Content-Type':'application/pdf'}});
                  }
                  if (url.includes('654321') || (url.includes('123456') && self.expired && !schoolCalls.length))
                    return new Response('<html>Login</html>', {headers:{'Content-Type':'text/html'}});
                  if (url.includes('654330'))
                    return new Response('<html>Verify you are human</html>', {headers:{'Content-Type':'text/html'}});
                  const response = new Response(new Uint8Array(500000), {headers:{'Content-Type':'application/pdf'}});
                  const target = url.includes('654322') ? 'https://example.org/file.pdf' :
                      'https://ieeexplore.ieee.org/files/article.pdf?arnumber=123456';
                  return Object.defineProperties(response, {redirected: {value: true}, url: {value: target}});
                };
                """
            worker.write_text(fixture + worker.read_text(encoding="utf-8"), encoding="utf-8")
            browser = driver.chromium.launch_persistent_context(folder / "profile", headless=True, channel="msedge",
                args=[f"--disable-extensions-except={extension}", f"--load-extension={extension}",
                      "--proxy-server=http://127.0.0.1:9"])
            try:
                target = browser.service_workers[0] if browser.service_workers else browser.wait_for_event("serviceworker")
                page = browser.new_page()
                self.assertEqual(self.wait_for_reply(page, target, "sent[0]?.type"), "watch")
                tabs = browser.pages
                target.evaluate("deliver({type:'article',article:'123456'})")
                self.assertEqual(target.evaluate("requests"), [])
                self.assertEqual(target.evaluate("sent.slice(1)"), [])
                target.evaluate("""deliver({type:'batch',state:'running',batch:'test',completed:0,total:2});
                                   deliver({type:'article', article:'123456'})""")
                page.wait_for_timeout(250)
                self.assertEqual(target.evaluate("chrome.action.getPopup({})"), "")
                self.assertTrue(target.evaluate("sent.at(-1).complete"))
                self.assertEqual(target.evaluate("sent.filter(m=>m.data).reduce((n,m)=>n+atob(m.data).length,0)"), 500000)
                target.evaluate("deliver({type:'article',article:'654321'})")
                page.wait_for_timeout(200)
                self.assertEqual(target.evaluate("sent.at(-1).error"), "access")
                self.assertEqual(target.evaluate("requests[0].slice(1,3)"), ["include", "follow"])
                target.evaluate("deliver({type:'article',article:'654322'})")
                page.wait_for_timeout(150)
                self.assertEqual(target.evaluate("sent.at(-1).error"), "redirect")
                target.evaluate("deliver({type:'article',article:'654323'})")
                page.wait_for_timeout(150)
                self.assertIn("different article", target.evaluate("sent.at(-1).error"))
                target.evaluate("""deliver({type:'batch',state:'complete',batch:'test',completed:2,total:2,attention:1});
                                   deliver({type:'article',article:'123456'})""")
                self.assertEqual(target.evaluate("requests.length"), 4)
                self.assertEqual(target.evaluate("chrome.action.getPopup({})"), "")
                self.assertEqual(tabs, browser.pages)
                self.assertEqual(page.url, "about:blank")
                self.exercise_background_login(page, target)
            finally:
                browser.close()

    def exercise_background_login(self, page, worker):
        from urllib.parse import parse_qs, urlsplit
        home = "https://ieeexplore.ieee.org/Xplore/home.jsp"
        logins = {
            "auth.elsevier.com": ("https://www.sciencedirect.com/science/article/pii/S123456", "entityID"),
            "fsso.springer.com": ("https://link.springer.com/article/10.1007/abc", "idp"),
            "sp.nature.com": ("https://www.nature.com/articles/s123456", "idp"),
            "onlinelibrary.wiley.com": ("https://onlinelibrary.wiley.com/doi/10.1002/abc", "idp"),
        }
        redirects = []
        sign_ins, posts = [], []
        form = FORM.replace('id="dl"', 'id="dl" type="button"') + """
            <script>window.addEventListener("load", () => {
              document.getElementById("dl").onclick = () => document.getElementById("fm1").submit();
            });</script>"""

        def serve(route):
            request = route.request
            address = urlsplit(request.url)
            if address.hostname in logins and address.query:
                article, parameter = logins[address.hostname]
                redirects.append((address.hostname, parse_qs(address.query).get(parameter)))
                destination = "https://" + urlsplit(article).hostname + "/"
                return route.fulfill(content_type="text/html", body=f"<script>location.replace('{destination}')</script>")
            if address.path == "/" and address.hostname in {urlsplit(a).hostname for a, _ in logins.values()}:
                return route.fulfill(content_type="text/html", body="Access restored")
            if request.url.startswith("https://ieeexplore.ieee.org/servlet/wayf.jsp?"):
                sign_ins.append(parse_qs(urlsplit(request.url).query))
                return route.fulfill(content_type="text/html", body=f"<script>location.replace('{LOGIN}')</script>")
            if request.url == LOGIN:
                if request.method == "POST":
                    posts.append(request.post_data)
                    return route.fulfill(content_type="text/html", body=f"<script>location.replace('{home}')</script>")
                return route.fulfill(content_type="text/html", body=form)
            if request.url == home:
                return route.fulfill(content_type="text/html", body="University access")
            route.abort()

        def request(batch, article, mode="if_needed"):
            worker.evaluate("""([batch, article, mode]) => {
                sent.length = 0;
                deliver({type:'batch', state:'running', batch, total:2, completed:0, institutionalSignIn:mode,
                         entityId:'https://idp.zjut.edu.cn/idp/shibboleth'});
                deliver({type:'article', article});
            }""", [batch, article, mode])
            return self.wait_for_reply(page, worker, "sent.at(-1)?.error || sent.at(-1)?.complete", 95)

        page.context.route("**/*", serve)
        tabs = list(page.context.pages)
        self.assertIs(request("active", "123456"), True)
        self.assertEqual(request("challenge", "654330"), "publisher verification")
        self.assertEqual(sign_ins, [])
        worker.evaluate("self.expired = true")
        self.assertIs(request("expired", "123456"), True)
        self.assertEqual(sign_ins, [{"entityId": ["https://idp.zjut.edu.cn/idp/shibboleth"], "url": [home]}])
        self.assertEqual(posts, ["username=sample&password=fixture"])
        self.assertEqual(request("expired", "654321"), "access")
        self.assertEqual(len(sign_ins), 1)
        self.assertEqual(tabs, page.context.pages)
        self.assertEqual(page.url, "about:blank")
        for article, _ in logins.values():
            self.assertIs(request("mixed", article), True)
            self.assertEqual(worker.evaluate("sent.at(-1).institutionalSignIn"), "returned")
            self.assertEqual(worker.evaluate("requests.at(-1)[3]"), True)
        self.assertEqual(redirects, [(host, ["https://idp.zjut.edu.cn/idp/shibboleth"]) for host in logins])
        self.assertIs(request("mixed", logins["fsso.springer.com"][0]), True)
        self.assertEqual(len(redirects), 4)
        self.assertEqual(len(posts), 1)
        self.assertEqual(tabs, page.context.pages)
        for code in (403, 503, 429):
            worker.evaluate("value => self.denied = value", code)
            size = worker.evaluate("requests.length")
            self.assertEqual(request(str(code), logins["auth.elsevier.com"][0]), f"HTTP {code}")
            self.assertEqual(worker.evaluate("requests.length"), size + 1)
        self.assertEqual(len(redirects), 7)
        self.assertEqual(request("disabled", logins["sp.nature.com"][0], None), "HTTP 429")
        self.assertEqual(len(redirects), 7)
        worker.evaluate("self.denied = null")
        form = FORM + '<input id="authcode">'
        self.assertEqual(request("resume", "123456", "restore"), "school verification")
        self.assertEqual(worker.evaluate("sent.at(-1).institutionalSignIn"), "started")
        self.assertEqual(request("resume", logins["sp.nature.com"][0]), "school verification")
        self.assertEqual(len(redirects), 7)
        self.assertEqual(worker.evaluate("schoolCalls"), ["school"])
        self.assertEqual(len(posts), 1)
        worker.evaluate("finishDownloads('resume')")
        self.assertEqual(len(page.context.pages), len(tabs) + 1)
        self.check_user_windows(worker)

    def check_user_windows(self, worker):
        actions = worker.evaluate("""async () => {
            const actions = [];
            const tab = {id: 7, url: chrome.runtime.getURL('batch.html#cold')};
            const window = {id: 8, tabs: [tab]};
            chrome.tabs.remove = async id => actions.push(id);
            chrome.windows.getAll = async () => [window];
            await finishDownloads(false);
            await finishDownloads('another');
            for (const windows of [
              [], [window, {id: 9}], [{tabs: [tab, {id: 9}]}],
              [{tabs: [{id: 7, url: 'about:blank'}]}],
              [{tabs: [{...tab, pendingUrl: 'https://example.org/'}]}]
            ]) {
              chrome.windows.getAll = async () => windows;
              await finishDownloads('cold');
            }
            chrome.windows.getAll = async () => [window];
            const search = chrome.downloads.search;
            chrome.downloads.search = async () => [{state: 'in_progress'}];
            await finishDownloads('cold');
            chrome.downloads.search = search;
            actions.push('idle');
            await finishDownloads('cold');
            return actions;
        }""")
        self.assertEqual(actions, ["idle", 7])

    def test_login_and_user_selected_download(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as temp, sync_playwright() as driver:
            folder = Path(temp)
            extension = folder / "extension"
            shutil.copytree(ROOT / "browser" / "extension", extension)
            # The fixture cannot contact a native host, a real account, or the browser download manager.
            manifest = json.loads((extension / "manifest.json").read_text())
            manifest["permissions"] = ["storage", "activeTab"]
            (extension / "manifest.json").write_text(json.dumps(manifest))
            worker = extension / "worker.js"
            fixture = """
                const calls = [];
                let saved;
                chrome.runtime.sendNativeMessage = async (_, msg) => {
                  calls.push(msg.type);
                  if (msg.type === 'school') return {status:'ready',account:'sample',password:'fixture'};
                  return {id:'0001',created:true};
                };
                chrome.downloads = {
                  download: async item => {
                    saved = {...item, state:'complete', byExtensionId: chrome.runtime.id,
                             finalUrl:item.url,filename:'/test/' + item.filename};
                    return 41;
                  },
                  search: async () => [saved],
                  onChanged: {addListener: () => {}}
                };
                """
            worker.write_text(fixture + worker.read_text(encoding="utf-8"), encoding="utf-8")
            browser = driver.chromium.launch_persistent_context(folder / "profile", headless=True, channel="msedge",
                args=[f"--disable-extensions-except={extension}", f"--load-extension={extension}",
                      "--proxy-server=http://127.0.0.1:9"])
            try:
                target = browser.service_workers[0] if browser.service_workers else browser.wait_for_event("serviceworker")
                self.assertTrue(target.url.startswith(install.ORIGIN))
                page = browser.new_page()
                self.exercise(page, target)
            finally:
                browser.close()

    def exercise(self, page, worker):
        posts = []
        form = FORM

        def serve(route):
            request = route.request
            if request.url == ARTICLE:
                return route.fulfill(content_type="text/html", body=f'<a href="{LOGIN}">Institutional Sign In</a>'
                                     '<a href="/files/123456.pdf">PDF</a>')
            if request.url == LOGIN:
                if request.method == "POST":
                    posts.append(request.post_data)
                    return route.fulfill(content_type="text/html", body=f"<script>location.replace('{ARTICLE}')</script>")
                return route.fulfill(content_type="text/html", body=form)
            route.abort()

        page.context.route("**/*", serve)
        page.goto(LOGIN)
        page.wait_for_timeout(250)
        self.assertEqual(worker.evaluate("calls"), [])
        for form in (FORM + '<input id="authcode">', FORM.replace("/cas/login", "https://example.org/"),
                     FORM.replace("<button", '<button formmethod="get"')):
            page.goto(ARTICLE)
            page.click("a:first-child")
            page.wait_for_timeout(250)
            self.assertEqual(worker.evaluate("calls"), [])
        form = FORM
        page.goto(ARTICLE)
        page.click("a:first-child")
        page.wait_for_url(ARTICLE)
        page.locator('a[href$=".pdf"]').wait_for(timeout=3000)
        self.assertEqual(posts, ["username=sample&password=fixture"])
        self.assertEqual(worker.evaluate("calls"), ["school"])
        worker.evaluate("""async url => {
            const [tab] = await chrome.tabs.query({active:true, currentWindow:true});
            await action({id:tab.id, url});
            await finish(41);
        }""", ARTICLE)
        self.assertEqual(worker.evaluate("calls"), ["school", "import"])
        self.assertFalse(worker.evaluate("saved.saveAs"))
        self.assertEqual(worker.evaluate("saved.url"), "https://ieeexplore.ieee.org/files/123456.pdf")
        self.assertEqual(worker.evaluate("storage.get(null)"), {})
