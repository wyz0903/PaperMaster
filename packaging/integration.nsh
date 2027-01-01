!include nsDialogs.nsh

!macro customPageAfterChangeDir
  Var CodexBox
  Var ClaudeBox
  Var CodexOption
  Var ClaudeOption
  Page custom AgentPage AgentLeave

  Function AgentPage
    !insertmacro MUI_HEADER_TEXT "智能体技能" "选择要安装或更新 PaperMaster 技能的客户端。"
    nsDialogs::Create 1018
    Pop $0
    ${NSD_CreateLabel} 0 0 100% 32u "安装程序将为当前用户配置 papermaster 命令。公开全文下载无需另装 Python 或浏览器扩展。"
    Pop $0
    ${NSD_CreateCheckbox} 0 38u 100% 14u "Codex（.agents\skills）"
    Pop $CodexBox
    ${NSD_CreateCheckbox} 0 58u 100% 14u "Claude Code（.claude\skills）"
    Pop $ClaudeBox
    ${If} ${FileExists} "$PROFILE\.codex\*.*"
    ${OrIf} ${FileExists} "$PROFILE\.agents\skills\papermaster\SKILL.md"
      ${NSD_Check} $CodexBox
    ${EndIf}
    ${If} ${FileExists} "$PROFILE\.claude\*.*"
      ${NSD_Check} $ClaudeBox
    ${EndIf}
    ${NSD_CreateLabel} 0 84u 100% 40u "勾选后将更新对应目录中的 PaperMaster 技能。安装后请重新启动客户端和终端。也可稍后从“帮助”菜单获取技能。"
    Pop $0
    nsDialogs::Show
  FunctionEnd

  Function AgentLeave
    StrCpy $CodexOption ""
    StrCpy $ClaudeOption ""
    ${NSD_GetState} $CodexBox $0
    ${If} $0 == ${BST_CHECKED}
      StrCpy $CodexOption "codex"
    ${EndIf}
    ${NSD_GetState} $ClaudeBox $0
    ${If} $0 == ${BST_CHECKED}
      StrCpy $ClaudeOption "claude"
    ${EndIf}
  FunctionEnd
!macroend

!macro customInstall
  ${If} ${Silent}
    ${If} ${FileExists} "$PROFILE\.agents\skills\papermaster\.papermaster-installer"
      StrCpy $CodexOption "codex"
    ${EndIf}
    ${If} ${FileExists} "$PROFILE\.claude\skills\papermaster\.papermaster-installer"
      StrCpy $ClaudeOption "claude"
    ${EndIf}
  ${EndIf}
  nsExec::ExecToLog '"$INSTDIR\resources\papermaster-agent\papermaster.exe" --setup-user install $CodexOption $ClaudeOption'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_OK|MB_ICONEXCLAMATION "命令行或技能配置失败。请在 PaperMaster 的帮助菜单中查看手动安装说明。" /SD IDOK
  ${EndIf}
  SendMessage ${HWND_BROADCAST} ${WM_SETTINGCHANGE} 0 "STR:Environment" /TIMEOUT=3000
!macroend

!macro customUnInstall
  StrCpy $0 "remove"
  ${If} ${isUpdated}
    StrCpy $0 "upgrade"
  ${EndIf}
  nsExec::ExecToLog '"$INSTDIR\resources\papermaster-agent\papermaster.exe" --setup-user $0'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_OK|MB_ICONEXCLAMATION "未能完成命令行或技能清理。请检查用户环境变量和所选客户端的 PaperMaster 技能目录。" /SD IDOK
  ${EndIf}
  SendMessage ${HWND_BROADCAST} ${WM_SETTINGCHANGE} 0 "STR:Environment" /TIMEOUT=3000
!macroend
