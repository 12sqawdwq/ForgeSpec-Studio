Unicode true
Name "ForgeSpec Studio"
!ifndef OUTPUT_DIR
  !define OUTPUT_DIR "/out"
!endif
!ifndef RELEASE_DIR
  !define RELEASE_DIR "target/x86_64-pc-windows-gnu/release"
!endif
OutFile "${OUTPUT_DIR}\ForgeSpec-Studio-x64-Setup.exe"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\ForgeSpec Studio"
Icon "icons/icon.ico"
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

!define uninstallKey "Software\Microsoft\Windows\CurrentVersion\Uninstall\ForgeSpecStudio"
Section
  SetOutPath "$INSTDIR"
  File "${RELEASE_DIR}\forgespec-studio.exe"
  File "${RELEASE_DIR}\WebView2Loader.dll"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\ForgeSpec Studio.lnk" "$INSTDIR\forgespec-studio.exe"
  WriteRegStr HKCU "${uninstallKey}" "DisplayName" "ForgeSpec Studio"
  WriteRegStr HKCU "${uninstallKey}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
SectionEnd

Section "Uninstall"
  Delete "$SMPROGRAMS\ForgeSpec Studio.lnk"
  Delete "$INSTDIR\forgespec-studio.exe"
  Delete "$INSTDIR\WebView2Loader.dll"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${uninstallKey}"
SectionEnd
