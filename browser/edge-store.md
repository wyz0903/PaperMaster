# PaperMaster for Microsoft Edge

## Submission files

Run `python packaging/build_browser.py` in the Windows build environment. Select the `PaperMaster-Edge-1.6.0.zip` file in `dist` for Partner Center. Upload `assets/icon128.png` as the listing logo. The package contains its manifest at the root and omits the development key. Use English for the listing and select Public visibility. The Edge Add-ons store identifier is `0RDCK9MD791F` and the extension identifier is `imadcnobafkadobmeccflnndmbhcfann`.

## Listing copy

**Name** PaperMaster

**Short description** Download and import accessible full texts in the background after you approve the list in chat.

**Description**

Save academic papers from Microsoft Edge to your personal PaperMaster library on Windows. This extension requires the PaperMaster desktop application with support for the Edge Add-ons version. The desktop interface is in Simplified Chinese.

Open a supported article and select PaperMaster on the toolbar to save an authorized full text. For several papers, review and approve the list in your connected research assistant. PaperMaster then retrieves the requested articles in the background. Check the extension badge for progress and review individual results with your assistant.

Supported sites include IEEE Xplore, ScienceDirect, Springer Nature Link, Nature, Wiley Online Library, ACM Digital Library, ACS Publications, Taylor & Francis Online and SAGE Journals. Availability depends on your access and the publisher’s terms. Your institution may require sign-in or additional verification. Optional saved-account sign-in is available for Zhejiang University of Technology.

To connect, install the latest compatible Windows release from the project website. In PaperMaster, open School access (学校访问), select Microsoft Edge, install or update the browser components and save. Enable the extension in Edge. On a blank page, select the PaperMaster toolbar icon. An OK badge confirms the local connection.

**Support** https://github.com/wyz0903/PaperMaster/issues

## Permission explanations

| Permission | Use |
| --- | --- |
| `nativeMessaging` | Exchange approved article requests, file data, import results and optional school sign-in information with the local PaperMaster host. |
| `storage` | Keep a random browser profile identifier, pending extension download identifiers and short-lived sign-in state. |
| `activeTab` | Identify the article or university page when the user invokes the toolbar action. |
| `downloads` | Save and check user-selected files, resume interrupted imports and avoid closing an unattended window during a download. |
| Publisher sites | Retrieve authorized article files using the user's session, including the ScienceDirect file delivery domain. The IEEE Xplore script identifies the selected file and institutional sign-in action. |
| University sign-in page | Check the supported Zhejiang University of Technology sign-in form and insert saved credentials only for a requested sign-in. |

The extension runs packaged code. It processes website content, selected article addresses, file data, local file paths, institutional identity and optional authentication information. Review the privacy disclosures against [the privacy notice](privacy.md) before submission.

## Certification notes and release checks

1. Verify the extension identifier in Partner Center against the two exact origins in `browser/install.py`. The Edge Add-ons version requires PaperMaster 1.10.1 or later.
2. Verify the [public privacy notice](https://github.com/wyz0903/PaperMaster/blob/main/browser/privacy.md), support address and Windows installer link before submission.
3. Install that Windows build, choose Edge in School access, install the local connection and save. Enable the matching extension. On a blank page, select its toolbar action. The badge should read OK. In School access, check the connection.
4. On a supported open article for which file saving is permitted, select the toolbar action. Refresh the desktop catalog after import. For an approved list, check that article requests run only after confirmation. No school credentials are required for the connection test. Use no real credentials in review notes.
5. Test cancellation and an offline browser, then submit for certification. Check the public listing link after approval.
