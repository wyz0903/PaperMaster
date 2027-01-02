# PaperMaster browser extension

Use your normal browser profile for a paper you are authorized to download and store. Read the [IEEE Xplore terms](https://ieeexplore.ieee.org/Xplorehelp/overview-of-ieee-xplore/terms-of-use) before use. Automated access to licensed full texts requires [separate authorization](https://developer.ieee.org/Chargeable_Full_Text_Requests).

## Install on Windows

Independent public files can be downloaded without browser components. Use the following steps only for browser sessions.

1. [Install the Windows desktop app](https://github.com/wyz0903/PaperMaster/releases/latest). Close the selected browser. In **School access**, choose your browser and select **Install or update browser components**. This registers the local host for your Windows account. Repeat this step if upgrading from a desktop version before 1.10.1.
2. Enable the extension in the browser profile you use for publisher access.
   - **Microsoft Edge** requires PaperMaster 1.10.1 or later. In 1.10.2, select **Get extension from Edge Add-ons** or open [PaperMaster on Microsoft Edge Add-ons](https://microsoftedge.microsoft.com/addons/detail/papermaster/imadcnobafkadobmeccflnndmbhcfann) in Edge. Select **Get** and confirm the requested permissions. Disable any previously loaded local copy. Developer mode is unnecessary.
   - **Google Chrome** users can open `chrome://extensions`, enable Developer mode, choose **Load unpacked** and select `%LOCALAPPDATA%\PaperMaster\extension`. Select **Reload** after updating the local files.
3. Select the PaperMaster toolbar icon on a blank page. An **OK** badge confirms that the browser can reach the local host. In **School access**, check the connection and save.
4. Enter your institution in **School access**. Choose a platform and select **Save and go to sign-in**. Use the university's official institutional login. Confirm that access is attributed to your institution. Each publisher has its own session and subscription coverage.
5. For background downloads with a research agent, install the agent skill from the Help menu. The installer can set up Codex and Claude Code. Restart the client after installation. Leave Google Chrome running if selected. Microsoft Edge can start on demand.

For a source build, run `python packaging/build_browser.py` with PyInstaller and pywin32 installed, then `python build/browser/dist/install.py --browser edge`. Use `--browser chrome` for Google Chrome.

## Supported article platforms

| Platform | Article identification | Institutional access |
| --- | --- | --- |
| IEEE Xplore | Document number | Direct institutional sign-in or existing session |
| Elsevier ScienceDirect | Publisher item identifier from a ScienceDirect link or Crossref | [Direct institutional sign-in](https://www.elsevier.support/elsevieraccess/answer/how-can-i-build-a-wayfless-url-to-elsevier-products) or existing session |
| Springer Nature Link and Nature | Article link or digital object identifier | [Direct institutional sign-in](https://support.springernature.com/en/support/solutions/articles/6000079269-construct-a-wayfless-url-in-shibboleth) or existing session |
| Wiley Online Library | Article link or digital object identifier | [Direct institutional sign-in](https://onlinelibrary.wiley.com/library-info/resources/technical-information) or existing session |
| ACM Digital Library, ACS Publications, Taylor & Francis Online and SAGE Journals | Article link or digital object identifier | Existing browser session or campus network |

The extension requests the article file for a supported record. Publisher viewers, additional authentication and access limits can prevent delivery. Use the publisher's download control and import an authorized file manually if direct delivery is unavailable. A publisher link does not establish subscription coverage.

## Confirm a list once in chat

Ask the agent to submit the selected papers using the [acquisition guide](../skill/references/acquisition.md).

1. Review the titles and sources in chat. Reply there to approve the entire list, request changes or cancel. Only the approved list enters the download queue. Public files can finish before the browser connects.
2. Downloads run without opening the extension or any article tabs. The extension uses the publisher session for authorized requests. The installed program retrieves independent public files directly, with the system proxy as a fallback for transport errors.
3. Hover over the icon for progress. **OK** indicates that all selections are in the active library. **!** indicates that at least one selection needs attention. The agent can read per-paper results. Reopening the same browser profile resumes a confirmed batch from the first unfinished paper.

When Edge is stopped, PaperMaster launches it in headless mode with its normal user data directory. An extension tab keeps the browser running until the local service finishes the approved queue. Only the new process inherits the batch identifier. The extension closes the matching launch tab when it is the only tab in the only window and there are no active downloads. Existing Edge sessions keep their windows and tabs. PaperMaster leaves Edge background and startup settings unchanged.

The local queue in `%LOCALAPPDATA%\PaperMaster\downloads.sqlite3` stores titles, source links, decisions and results. The queue records the destination library when the draft is submitted. The host accepts files up to 64 MiB, checks the title against the article heading, and retains the managed library copy. If the desktop was open during import, press F5 to refresh its catalog.

## Institutional sign-in for approved lists

At Zhejiang University of Technology, choose the university in **School access**, select **Save or change school account**, and enter credentials in the Windows dialog. Enable institutional sign-in for confirmed downloads and save. Windows Credential Manager holds the account. Delete the `PaperMaster/IEEE Xplore/oauth.zjut.edu.cn` entry there to remove it. Only the official Zhejiang University of Technology sign-in form can receive those credentials.

At other institutions, request the identity provider's entity identifier from the library. Enter its secure address in **School access** and enable institutional sign-in. A supported platform can redirect through the university's single sign-on session. Users complete any password, verification or additional factor requested by their school. If the identifier is unavailable, leave it blank, sign in on the selected platform and keep the same browser profile. Typing a university name alone supplies no authentication.

With automatic sign-in enabled, ScienceDirect, Springer Nature Link, Nature and Wiley start institutional sign-in before the first file request to each platform in an approved list. IEEE Xplore first tries the existing session. Each platform can initiate sign-in once per list. If the university requests verification, PaperMaster stops automatic sign-in for the list. Complete verification in the normal browser profile before resuming. An existing visible browser keeps the verification page open.

After restoring access, use the [same approved batch](../skill/references/acquisition.md#resume-after-sign-in) to resume the interrupted papers. Rate limits remain in effect.

## Save a single paper manually

1. Open the article in your browser. If prompted, select **Institutional Sign In**, then **Zhejiang University of Technology**. The extension checks the university page and form destination before filling the saved account once. If the university page opened separately, select PaperMaster there to request sign-in. Complete any additional verification yourself.
2. Open the authorized full text and select PaperMaster on the toolbar. The extension recognizes supported article addresses. On IEEE Xplore it uses the displayed file or a single matching link. A download runs in the background without changing the selected tab. The browser can still prompt according to your download settings.
3. **OK** indicates a successful import or an existing record. Hover over the icon for the identifier. The downloaded file stays in the PaperMaster subdirectory of the browser's download folder. **!** indicates that a step needs attention. If the viewer provides no direct file, use the publisher's download control and drop the permitted local copy into PaperMaster.

The extension uses a short-lived tab identifier for sign-in and tracks only downloads it initiates. It passes the completed local file path to the native host. The host validates the file and uses the PaperMaster library's local importer. It accepts requests from the registered extension identifier only. The extension stores neither credentials nor browser cookies.

To remove the extension, use the browser's extensions page. Remove the current user's `Software\Microsoft\Edge\NativeMessagingHosts\org.papermaster.browser` registry entry (for Chrome, use `Software\Google\Chrome\NativeMessagingHosts\org.papermaster.browser`). If no browser uses the host, remove the `extension` and `browser-host` subdirectories under `%LOCALAPPDATA%\PaperMaster`.
