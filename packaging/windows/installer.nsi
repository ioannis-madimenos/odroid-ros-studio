; The installer for Windows, built by build.py. For one user, without administrator rights.
;   setup.exe /S               without questions (exit code 2: the app is open)
;   setup.exe /S /D=C:\folder  into another folder
Target amd64-unicode
!ifdef FAST
  SetCompressor zlib
!else
  SetCompressor /SOLID lzma
  SetCompressorDictSize 64
!endif
!include MUI2.nsh
!include LogicLib.nsh
!include FileFunc.nsh
!include WinVer.nsh
!include Win\COM.nsh
!include Win\Propkey.nsh

!define NAME "ODROID ROS Studio"
!define ID "odroid-ros-studio"
!define APP_ID "ioannis-madimenos.odroid-ros-studio"      ; WINDOWS_APP_ID in computer.py
; -E -s: never mixed with a Python the user has installed; utf8: like on Linux
!define PYTHON_ARGS "-E -s -X utf8"
!define UNINSTALL "Software\Microsoft\Windows\CurrentVersion\Uninstall\${ID}"

Name "${NAME}"
OutFile "${OUT}"
RequestExecutionLevel user
ManifestDPIAware true
ManifestSupportedOS Win10
InstallDir "$LOCALAPPDATA\Programs\${NAME}"
InstallDirRegKey HKCU "Software\${ID}" "InstallDir"
BrandingText "${NAME} ${VERSION}"
AllowSkipFiles off
ShowInstDetails nevershow
ShowUninstDetails nevershow

VIProductVersion "${VERSION4}"
VIAddVersionKey "ProductName" "${NAME}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "FileDescription" "${NAME} Setup"
VIAddVersionKey "LegalCopyright" "ioannis-madimenos"

!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Start ${NAME}"
!define MUI_FINISHPAGE_RUN_FUNCTION StartApp
!define MUI_FINISHPAGE_SHOWREADME ""
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Put a shortcut on the desktop"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION DesktopShortcut
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

; Windows does not let anybody change the files of a running program: this is how we notice that the app is open.
!macro BusyFile file
  ${If} ${FileExists} "$INSTDIR\${file}"
    ClearErrors
    FileOpen $1 "$INSTDIR\${file}" a
    ${If} ${Errors}
      StrCpy $0 1
    ${Else}
      FileClose $1
    ${EndIf}
  ${EndIf}
!macroend
!macro WaitForApp un
Function ${un}WaitForApp
  again:
  StrCpy $2 0
  ${Do}
    StrCpy $0 0
    !insertmacro BusyFile "python\pythonw.exe"
    !insertmacro BusyFile "python\python.exe"
    !insertmacro BusyFile "python\Lib\site-packages\PySide6\QtWebEngineProcess.exe"
    ${If} $0 = 0
      Return
    ${EndIf}
    IntOp $2 $2 + 1
    Sleep 500                    ; it may be closing just now
  ${LoopUntil} $2 >= 8
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "${NAME} is open. Please close it, then press Retry." /SD IDCANCEL IDRETRY again
  SetErrorLevel 2
  Quit
FunctionEnd
!macroend
!insertmacro WaitForApp ""
!insertmacro WaitForApp "un."

; Only what we have put there: a folder of ours is known by its file app\.packaged
!macro RemoveApp dir
  ${If} ${FileExists} "${dir}\app\.packaged"
    RMDir /r "${dir}\python"
    RMDir /r "${dir}\licenses"
    RMDir /r "${dir}\app"
  ${EndIf}
!macroend

; A shortcut that belongs to the window of the app: its name in the taskbar, and "Pin to taskbar" works
!macro Shortcut link args id
  CreateShortcut "${link}" "$INSTDIR\python\pythonw.exe" '${PYTHON_ARGS} "$INSTDIR\app\studio.py"${args}' "$INSTDIR\odroid-ros-studio.ico" 0 SW_SHOWNORMAL "" "Program your robot with building blocks"
  !insertmacro ComHlpr_CreateInProcInstance ${CLSID_ShellLink} ${IID_IShellLink} r0 ""
  ${If} $0 P<> 0
    ${IUnknown::QueryInterface} $0 '("${IID_IPersistFile}",.r1)'
    ${If} $1 P<> 0
      ${IPersistFile::Load} $1 '("${link}",2)'
      ${IUnknown::QueryInterface} $0 '("${IID_IPropertyStore}",.r2)'
      ${If} $2 P<> 0
        System::Call 'OLEAUT32::SysAllocString(w "${id}")p.r5'
        System::Call '*${SYSSTRUCT_PROPERTYKEY}(${PKEY_AppUserModel_ID})p.r3'
        System::Call '*(&i2 8,&i2,&i2,&i2,p r5,p)p.r4'           ; a PROPVARIANT with a VT_BSTR
        ${IPropertyStore::SetValue} $2 '($3,$4)'
        ${IPropertyStore::Commit} $2 ""
        System::Free $3
        System::Free $4
        System::Call 'OLEAUT32::SysFreeString(p r5)'
        ${IUnknown::Release} $2 ""
        ${IPersistFile::Save} $1 '("${link}",1)'
      ${EndIf}
      ${IUnknown::Release} $1 ""
    ${EndIf}
    ${IUnknown::Release} $0 ""
  ${EndIf}
!macroend

Function .onInit
  ${IfNot} ${AtLeastBuild} 17763
    MessageBox MB_OK|MB_ICONSTOP "${NAME} needs Windows 10 (version 1809) or newer." /SD IDOK
    SetErrorLevel 3
    Quit
  ${EndIf}
FunctionEnd

Function StartApp
  Exec '"$INSTDIR\python\pythonw.exe" ${PYTHON_ARGS} "$INSTDIR\app\studio.py"'
FunctionEnd

Function DesktopShortcut
  !insertmacro Shortcut "$DESKTOP\${NAME}.lnk" "" "${APP_ID}"
FunctionEnd

Section
  ; never into a folder with other things in it: an update empties the folders in it
  ${If} ${FileExists} "$INSTDIR\*.*"
  ${AndIfNot} ${FileExists} "$INSTDIR\app\.packaged"
    ${DirState} "$INSTDIR" $0
    ${If} $0 = 1
      StrCpy $INSTDIR "$INSTDIR\${NAME}"
    ${EndIf}
  ${EndIf}
  Call WaitForApp
  ReadRegStr $R0 HKCU "Software\${ID}" "InstallDir"      ; an older version in another folder
  GetFullPathName $R0 "$R0"
  GetFullPathName $R1 "$INSTDIR"
  ${If} $R0 == $R1
    StrCpy $R0 ""
  ${ElseIf} $R0 != ""
    StrCpy $R2 $INSTDIR
    StrCpy $INSTDIR $R0
    Call WaitForApp
    StrCpy $INSTDIR $R2
  ${EndIf}
  !insertmacro RemoveApp "$INSTDIR"

  SetOutPath "$INSTDIR\app"
  File "${STAGE}\app\.packaged"
  SetOutPath "$INSTDIR"
  File "/oname=odroid-ros-studio.ico" "${ICON}"
  File /r "${STAGE}\*.*"
  WriteUninstaller "$INSTDIR\uninstall.exe"

  SetOutPath "$PROFILE"          ; the app starts in the folder of the user, and the shortcuts don't hold the program folder
  !insertmacro Shortcut "$SMPROGRAMS\${NAME}.lnk" "" "${APP_ID}"
  !insertmacro Shortcut "$SMPROGRAMS\${NAME} (safe mode).lnk" " --no-gpu" "${APP_ID}.safe-mode"      ; the Start menu shows one entry for each id
  ${If} ${FileExists} "$DESKTOP\${NAME}.lnk"
    !insertmacro Shortcut "$DESKTOP\${NAME}.lnk" "" "${APP_ID}"
  ${EndIf}

  ${If} $R0 != ""
  ${AndIf} ${FileExists} "$R0\app\.packaged"
    !insertmacro RemoveApp "$R0"
    Delete "$R0\odroid-ros-studio.ico"
    Delete "$R0\uninstall.exe"
    RMDir "$R0"
  ${EndIf}
  WriteRegStr HKCU "Software\${ID}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayName" "${NAME}"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayIcon" "$INSTDIR\odroid-ros-studio.ico"
  WriteRegStr HKCU "${UNINSTALL}" "Publisher" "ioannis-madimenos"
  WriteRegStr HKCU "${UNINSTALL}" "URLInfoAbout" "https://github.com/ioannis-madimenos/odroid-ros-studio"
  WriteRegStr HKCU "${UNINSTALL}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr HKCU "${UNINSTALL}" "QuietUninstallString" '"$INSTDIR\uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINSTALL}" "EstimatedSize" ${SIZE_KB}
  WriteRegDWORD HKCU "${UNINSTALL}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL}" "NoRepair" 1
SectionEnd

; Programs, robots and settings stay in %APPDATA%\odroid-ros-studio, as on Linux.
Section "Uninstall"
  Call un.WaitForApp
  !insertmacro RemoveApp "$INSTDIR"
  Delete "$INSTDIR\odroid-ros-studio.ico"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  ReadRegStr $R0 HKCU "Software\${ID}" "InstallDir"
  GetFullPathName $R0 "$R0"
  GetFullPathName $R1 "$INSTDIR"
  ${If} $R0 == $R1                ; else they belong to a newer one in another folder
  ${OrIf} $R0 == ""
    Delete "$SMPROGRAMS\${NAME}.lnk"
    Delete "$SMPROGRAMS\${NAME} (safe mode).lnk"
    Delete "$DESKTOP\${NAME}.lnk"
    DeleteRegKey HKCU "${UNINSTALL}"
    DeleteRegKey HKCU "Software\${ID}"
  ${EndIf}
SectionEnd
