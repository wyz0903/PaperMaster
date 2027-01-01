# PaperMaster for Microsoft Edge

## Submission files

Run `python packaging/build_browser.py` in the Windows build environment. Select the `PaperMaster-Edge-1.6.0.zip` file in `dist` for Partner Center. Upload `assets/icon128.png` as the listing logo. The package contains its manifest at the root and omits the development key. Use English for the listing and select Hidden visibility for the initial distribution.

## Listing copy

**Name** PaperMaster

**Short description** Download and import accessible full texts in the background after you approve the list in chat.

**Description**

Save academic papers to your personal PaperMaster library on Windows. Open a supported article in Microsoft Edge and select PaperMaster to save an authorized full text. You can also approve a list in a connected research assistant and let PaperMaster retrieve the papers in the background. Check progress on the extension icon and review each result with your assistant.

PaperMaster works with IEEE Xplore, ScienceDirect, Springer Nature Link, Nature, Wiley Online Library, ACM Digital Library, ACS Publications, Taylor & Francis Online and SAGE Journals. It uses the access available to your browser profile. Your institution may ask you to sign in or complete verification. Subscription coverage and publisher terms apply.

Install PaperMaster 1.10.0 for Windows and register the browser components under School access. Choose Microsoft Edge and save. Check the connection there after installing this extension. The desktop application is required for local imports.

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

1. Register a Microsoft Edge developer account and upload the package as a draft. Confirm the assigned extension identifier. Set the exact store origin in `browser/install.py` and rebuild the Windows installer before testing the store build. The development host currently accepts only the unpacked extension identifier. Never allow arbitrary origins.
2. Publish the privacy notice at a publicly accessible address, confirm the support address and provide a tested Windows installer link to reviewers. Use the assigned listing link for the desktop installation prompt. Verify both links before submission.
3. Install that Windows build, choose Edge in School access, install the local connection and save. Enable the matching extension. On a blank page, select its toolbar action. The badge should read OK. In School access, check the connection.
4. On a supported open article for which file saving is permitted, select the toolbar action. Refresh the desktop catalog after import. For an approved list, check that article requests run only after confirmation. No school credentials are required for the connection test. Use no real credentials in review notes.
5. Test cancellation and an offline browser, then submit for certification. Share the hidden listing link only after approval.
