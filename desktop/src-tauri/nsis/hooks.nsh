; Перед копированием файлов закрываем запущенный Clip Factory и его процессы.
; Иначе NSIS не может перезаписать clipfactory-core.exe / piper.exe / ffmpeg.exe.
!macro CF_KILL_ALL
  nsExec::ExecToStack 'taskkill /IM clipfactory.exe /F /T'
  Pop $0
  Pop $1
  nsExec::ExecToStack 'taskkill /IM clipfactory-core.exe /F /T'
  Pop $0
  Pop $1
  Sleep 700
!macroend

!macro NSIS_HOOK_PREINSTALL
  !insertmacro CF_KILL_ALL
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro CF_KILL_ALL
!macroend
