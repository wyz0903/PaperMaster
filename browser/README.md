# PaperMaster browser extension

Use your normal browser profile for a paper you are authorized to download and store. Read the [IEEE Xplore terms](https://ieeexplore.ieee.org/Xplorehelp/overview-of-ieee-xplore/terms-of-use) before use. Automated access to licensed full texts requires [separate authorization](https://developer.ieee.org/Chargeable_Full_Text_Requests).

## Install on Windows

1. Choose Microsoft Edge or Google Chrome. For automatic university form completion, select Zhejiang University of Technology in the desktop School access settings. Public downloads work without this setting.
2. With the browser closed, run `python "$env:LOCALAPPDATA\Programs\PaperMaster\resources\browser\install.py" --browser edge` in PowerShell to install or update the current user's extension and native messaging host. For Chrome, use `--browser chrome`. From a source checkout, run `python packaging/build_browser.py` with PyInstaller and pywin32 installed, then `python build/browser/dist/install.py --browser edge`.
3. Open `edge://extensions` or `chrome://extensions`, turn on Developer mode and choose **Load unpacked**. Select the printed directory, normally `%LOCALAPPDATA%\PaperMaster\extension`. For an existing installation, select **Reload** once. Pin PaperMaster to the toolbar.
4. Select PaperMaster on an unrelated web page to check the local connection. An **OK** badge confirms that the browser can reach the host.
5. To save or replace the university account, run `python scripts/school_login.py` privately from the installed skill directory. Both prompts hide input. Delete the `PaperMaster/IEEE Xplore/oauth.zjut.edu.cn` entry in Windows Credential Manager to remove it.

## Confirm a list once in chat

Update the agent skill with `python packaging/build_skill.py --target "$HOME\.agents\skills\papermaster"` in PowerShell. Ask the agent to submit the selected papers using the [acquisition guide](../skill/references/acquisition.md).

1. Review the titles and sources in chat. Reply there to approve the entire list, request changes or cancel. Only the approved list enters the download queue.
2. With Microsoft Edge selected in School access, confirmation starts Edge in the background if it is closed. For Google Chrome, keep the browser open. Downloads run without opening the extension or any article tabs. The extension uses the current session for permitted IEEE Xplore requests. The local host retrieves public files directly, with the system proxy as a fallback for transport errors.
3. Hover over the icon for progress. **OK** indicates that all selections are in the active library. **!** indicates that at least one selection needs attention. The agent can read per-paper results. Reopening the same browser profile resumes a confirmed batch from the first unfinished paper.

When PaperMaster starts Edge, only that process inherits the approved batch identifier. After the queue drains, the extension closes its own minimized sign-in tab. If no window was needed, it briefly creates and closes a minimized blank tab so Edge can exit normally. Existing sessions, user activity, verification prompts and active browser downloads prevent automatic exit. PaperMaster leaves Edge background and startup settings unchanged.

The local queue in `%LOCALAPPDATA%\PaperMaster\downloads.sqlite3` stores titles, source links, decisions and results. The browser host uses its `PAPERMASTER_LIBRARY` setting or the default personal library. The host accepts files up to 64 MiB, checks the title against the article heading, and retains the managed library copy. If the desktop was open during import, press F5 to refresh its catalog.

## Institutional sign-in for approved lists

Automatic sign-in is optional. In School access, select Zhejiang University of Technology and enable automatic sign-in for confirmed downloads. The extension uses the existing IEEE Xplore session first. If it needs a new session it opens the institution's sign-in link in an inactive tab or a minimized window. Only the sign-in tab for this request can use the saved university account automatically. In an existing window, the extension closes its tab on return to IEEE Xplore. If it created a minimized window, it keeps the session open until the batch finishes. Verification challenges stay open for the user.

After restoring access, use the [same approved batch](../skill/references/acquisition.md#resume-after-sign-in) to resume the interrupted papers. Rate limits remain in effect.

## Save a single paper manually

1. Open the article in your browser. If prompted, select **Institutional Sign In**, then **Zhejiang University of Technology**. The extension checks the university page and form destination before filling the saved account once. If the university page opened separately, select PaperMaster there to request sign-in. Complete any additional verification yourself.
2. Open the authorized full text and select PaperMaster on the toolbar. The extension uses the displayed file or a single matching link. A download runs in the background without changing the selected tab. The browser can still prompt according to your download settings.
3. **OK** indicates a successful import or an existing record. Hover over the icon for the identifier. The downloaded file stays in the PaperMaster subdirectory of the browser's download folder. **!** indicates that a step needs attention. If the viewer provides no direct file, use the publisher's download control and drop the permitted local copy into PaperMaster.

The extension uses a short-lived tab identifier for sign-in and tracks only downloads it initiates. It passes the completed local file path to the native host. The host validates the file and uses the PaperMaster library's local importer. It accepts requests from the registered extension identifier only. The extension stores neither credentials nor browser cookies.

To remove the extension, use the browser's extensions page. Remove the current user's `Software\Microsoft\Edge\NativeMessagingHosts\org.papermaster.browser` registry entry (for Chrome, use `Software\Google\Chrome\NativeMessagingHosts\org.papermaster.browser`). If no browser uses the host, remove the `extension` and `browser-host` subdirectories under `%LOCALAPPDATA%\PaperMaster`.
