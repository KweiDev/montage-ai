; Montage 0.5.8 NSIS packaging contract. Run makensis /DAPP_VERSION=0.5.8 /DRELEASE_ROOT=<absolute path> montage-installer.nsi
!ifndef APP_VERSION
  !error "APP_VERSION is required"
!endif
!ifndef RELEASE_ROOT
  !error "RELEASE_ROOT is required"
!endif
!define MUI_ICON "${RELEASE_ROOT}\_internal\montage\packaging\montage-transparent.ico"
!define MUI_UNICON "${RELEASE_ROOT}\_internal\montage\packaging\montage-transparent.ico"
Unicode true
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\Montage"
InstallDirRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Montage" "InstallLocation"
Name "Montage"
OutFile "Montage-${APP_VERSION}-win-x64.exe"
SetCompressor /SOLID lzma
!include "MUI2.nsh"
!include "nsDialogs.nsh"
!include "FileFunc.nsh"
Var DataDir
Var PreviousDataDir
Var DataInput
Var DataBrowse
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
Page custom DataPageCreate DataPageLeave
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"
Function .onInit
  ReadRegStr $DataDir HKCU "Software\Montage" "DataRoot"
  StrCmp $DataDir "" 0 dataReady
  IfFileExists "$LOCALAPPDATA\Montage\montage.sqlite3" 0 noLegacyData
  StrCpy $DataDir "$LOCALAPPDATA\Montage"
  Goto dataReady
  noLegacyData:
  StrCpy $DataDir "$LOCALAPPDATA\Montage\Data"
  dataReady:
  StrCpy $PreviousDataDir $DataDir
  ${GetOptions} "$CMDLINE" "/DATADIR=" $0
  StrCmp $0 "" noDataOverride
  StrCpy $DataDir $0
  noDataOverride:
  ${GetOptions} "$CMDLINE" "/SOURCEDATADIR=" $0
  StrCmp $0 "" checkRunning
  StrCpy $PreviousDataDir $0
  checkRunning:
  System::Call 'kernel32::OpenMutexW(i 0x00100000, i 0, w "Local\MontageInstallerLock") p .r0'
  StrCmp $0 0 done
  System::Call 'kernel32::CloseHandle(p r0)'
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Montage 正在运行。请先关闭应用，再点击“重试”。安装程序不会结束正在运行的任务。" IDRETRY checkRunning
  Abort
  done:
FunctionEnd

Function DataPageCreate
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 33u "请选择用户数据保存位置。可与程序选择同一目录；此时数据保存在该目录的 UserData 文件夹。卸载程序会保留数据库和图片。"
  Pop $0
  ${NSD_CreateText} 0 42u 79% 13u "$DataDir"
  Pop $DataInput
  ${NSD_CreateBrowseButton} 81% 42u 19% 13u "浏览..."
  Pop $DataBrowse
  ${NSD_OnClick} $DataBrowse DataBrowseClick
  nsDialogs::Show
FunctionEnd

Function DataBrowseClick
  Pop $0
  ${NSD_GetText} $DataInput $1
  nsDialogs::SelectFolderDialog "选择 Montage 用户数据目录" "$1"
  Pop $1
  StrCmp $1 "error" +2
  ${NSD_SetText} $DataInput "$1"
FunctionEnd

Function DataPageLeave
  ${NSD_GetText} $DataInput $DataDir
  Call CheckLocations
FunctionEnd

Function TrimTrailingSlash
  Exch $0
  StrLen $1 $0
  IntCmp $1 3 done done maybeTrim
  maybeTrim:
  StrCpy $2 $0 1 -1
  StrCmp $2 "\" 0 done
  IntOp $1 $1 - 1
  StrCpy $0 $0 $1
  done:
  Exch $0
FunctionEnd

Function CheckLocations
  StrCmp $DataDir "" 0 +3
  MessageBox MB_OK|MB_ICONEXCLAMATION "请选择用户数据保存目录。"
  Abort
  Push $DataDir
  Call TrimTrailingSlash
  Pop $DataDir
  Push $INSTDIR
  Call TrimTrailingSlash
  Pop $0
  normalizeLocation:
  StrCmp $DataDir $0 nestedData
  ; If the program is below the chosen data directory, place data in its
  ; UserData child.  This keeps both program cleanup and data copy safe.
  StrCpy $1 $DataDir 1 -1
  StrCmp $1 "\" 0 +3
  StrCpy $1 "$DataDir"
  Goto prefixReady
  StrCpy $1 "$DataDir\"
  prefixReady:
  StrLen $2 $1
  StrCpy $3 $0 $2
  StrCmp $1 $3 nestedData
  ; _internal is removed as a program payload during uninstall, so keep
  ; user data outside it even if this location was selected explicitly.
  StrCpy $1 "$0\_internal"
  StrCmp $DataDir $1 internalData
  StrCpy $1 "$0\_internal\"
  StrLen $2 $1
  StrCpy $3 $DataDir $2
  StrCmp $1 $3 internalData
  Return
  nestedData:
  StrCpy $1 $DataDir 1 -1
  StrCmp $1 "\" rootData
  StrCpy $DataDir "$DataDir\UserData"
  Goto normalizeLocation
  rootData:
  StrCpy $0 "UserData"
  StrCpy $DataDir "$DataDir$0"
  Push $INSTDIR
  Call TrimTrailingSlash
  Pop $0
  Goto normalizeLocation
  internalData:
  StrCpy $DataDir "$0\UserData"
FunctionEnd

Function un.onInit
  ReadRegStr $DataDir HKCU "Software\Montage" "DataRoot"
  checkRunningUninstall:
  System::Call 'kernel32::OpenMutexW(i 0x00100000, i 0, w "Local\MontageInstallerLock") p .r0'
  StrCmp $0 0 uninstallReady
  System::Call 'kernel32::CloseHandle(p r0)'
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Montage 正在运行。请先关闭应用，再点击“重试”。" IDRETRY checkRunningUninstall
  Abort
  uninstallReady:
FunctionEnd
Section "Install"
  SetShellVarContext current
  Call CheckLocations
  ; Launcher performs single-instance lock, pre-upgrade backup, migration and health check on first start.
  SetOutPath "$INSTDIR"
  File /r "${RELEASE_ROOT}\*"
  Delete "$TEMP\montage-install-data-error.txt"
  ExecWait '"$INSTDIR\MontageLauncher.exe" --prepare-data "$PreviousDataDir" "$DataDir" "$INSTDIR"' $0
  StrCmp $0 0 dataPrepared
  StrCpy $1 "DATA_PREPARATION_FAILED"
  ClearErrors
  FileOpen $2 "$TEMP\montage-install-data-error.txt" r
  IfErrors showDataError
  FileRead $2 $1
  FileClose $2
  showDataError:
  MessageBox MB_OK|MB_ICONSTOP "用户数据目录未设置成功（$1）。原数据没有删除，请检查所选目录及磁盘空间后重试。"
  Abort
  dataPrepared:
  ; Remove only obsolete program files after user data has been prepared.
  ; Never delete the whole _internal tree: a legacy data root may be inside it.
  Delete "$INSTDIR\_internal\montage\apps\web\stage3_collection.js"
  Delete "$INSTDIR\_internal\montage\packages\contracts\crawler.schema.json"
  Delete "$INSTDIR\_internal\montage\apps\api\collection.py"
  Delete "$INSTDIR\_internal\montage\packages\application\collection.py"
  Delete "$INSTDIR\_internal\montage\packages\persistence\collection.py"
  RMDir /r "$INSTDIR\_internal\montage\packages\crawler_host"
  RMDir /r "$INSTDIR\_internal\montage\packages\crawler_protocol"
  RMDir /r "$INSTDIR\_internal\montage\packages\crawler_adapters"
  RMDir /r "$INSTDIR\_internal\montage\node"
  RMDir /r "$INSTDIR\_internal\montage\node_modules"
  IfFileExists "$INSTDIR\_internal\montage\packages\crawler_host\*.*" crawlerCleanupFailed
  IfFileExists "$INSTDIR\_internal\montage\packages\crawler_adapters\*.*" crawlerCleanupFailed
  IfFileExists "$INSTDIR\_internal\montage\node\node.exe" crawlerCleanupFailed
  Goto crawlerCleanupDone
  crawlerCleanupFailed:
  MessageBox MB_OK|MB_ICONSTOP "旧版采集程序未能清理。请关闭应用并重新安装。"
  Abort
  crawlerCleanupDone:
  WriteRegStr HKCU "Software\Montage" "DataRoot" "$DataDir"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\Montage"
  Delete "$SMPROGRAMS\Montage\Montage.lnk"
  Delete "$DESKTOP\Montage.lnk"
  CreateShortcut "$SMPROGRAMS\Montage\Montage.lnk" "$INSTDIR\MontageLauncher.exe" "" "$INSTDIR\_internal\montage\packaging\montage-transparent.ico" 0
  CreateShortcut "$DESKTOP\Montage.lnk" "$INSTDIR\MontageLauncher.exe" "" "$INSTDIR\_internal\montage\packaging\montage-transparent.ico" 0
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Montage" "DisplayName" "Montage"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Montage" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Montage" "DisplayIcon" "$INSTDIR\_internal\montage\packaging\montage-transparent.ico"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Montage" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Montage" "UninstallString" '"$INSTDIR\Uninstall.exe"'
SectionEnd
Section "Uninstall"
  SetShellVarContext current
  ; Delete only known program payloads.  Data may live below $INSTDIR.
  IfSilent skipDataNotice
  MessageBox MB_OK|MB_ICONINFORMATION "卸载仅移除程序。您的数据仍保留在 $DataDir，可自行备份或删除。"
  skipDataNotice:
  Delete "$DESKTOP\Montage.lnk"
  Delete "$SMPROGRAMS\Montage\Montage.lnk"
  RMDir "$SMPROGRAMS\Montage"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Montage"
  Delete "$INSTDIR\MontageLauncher.exe"
  Delete "$INSTDIR\release-manifest.json"
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
