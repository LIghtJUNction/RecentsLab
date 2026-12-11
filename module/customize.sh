# This file is only included in the experimental AVD build.
[ "$(getprop ro.build.version.sdk)" = 36 ] || abort "API 36 only"
[ "$(getprop ro.product.model)" != PHK110 ] || abort "PHK110 is probe only"
[ -z "$(getprop ro.build.version.oplusrom)" ] || abort "ColorOS is probe only"
[ "$(getprop ro.kernel.qemu)" = 1 ] || [ "$(getprop ro.boot.qemu)" = 1 ] || abort "Emulator only"
case "$(getprop ro.hardware)" in ranchu|goldfish) ;; *) abort "AVD required" ;; esac
case "$(getprop ro.build.type)" in userdebug|eng) ;; *) abort "Debug image required" ;; esac
ui_print "No change until the snapshot verifier explicitly stages an adapter."
