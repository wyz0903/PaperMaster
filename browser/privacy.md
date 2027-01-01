# PaperMaster extension privacy notice

PaperMaster connects Microsoft Edge to your local PaperMaster desktop application on Windows. It uses selected article addresses, publication details, file contents and download paths to save papers you request. When you use the toolbar on a supported page, the extension identifies the selected paper or sign-in action. For an approved list, the local application sends article requests to the extension. The extension returns the file or an error to the local application.

## Browser and institution

The extension contacts the selected publisher and its authorized file delivery sites using your browser session. If you choose institutional sign-in, the publisher and your institution process the sign-in request. Their privacy policies apply. The extension does not copy your browser cookies to the desktop application.

If you choose to save a Zhejiang University of Technology account, the desktop application stores the account in Windows Credential Manager. For a requested sign-in, the local host passes those credentials to the extension for the verified university form. The extension does not save your password in extension storage. You complete additional verification yourself.

## Local storage and removal

The extension keeps a random profile identifier and pending download references in browser storage. Temporary sign-in records use session storage. Removing the extension clears its browser storage. The desktop application keeps your library, settings, download queue, source addresses, decisions and results locally. Manual downloads can also remain in the browser download folder. Removing the extension leaves these files in place.

Use PaperMaster to manage library records and your browser to manage downloaded files. To remove a saved university account, delete the `PaperMaster/IEEE Xplore/oauth.zjut.edu.cn` entry in Windows Credential Manager. After closing the browser and stopping downloads, you can clear local queue history by removing `%LOCALAPPDATA%\PaperMaster\downloads.sqlite3`. This also removes unfinished lists.

PaperMaster does not sell personal information or send extension activity to an advertising or analytics service. If you use an external research assistant, the information you share with it is subject to that service's policies.

For support, visit [PaperMaster issues](https://github.com/wyz0903/PaperMaster/issues). Keep credentials, personal details and private publication records out of public reports.
