# RecentsLab

独立的 Android 16 最近任务适配实验，采用 MIT 许可。公开安装包只做诊断。它不修改 OmaLauncher，也不更改默认桌面。

[下载探测版](https://github.com/LIghtJUNction/RecentsLab/releases) · [验证记录](docs/results.md) · [实验与回滚](docs/lab.md)

## 两个入口

返回首页时，系统查找默认 HOME。进入最近任务时，框架读取 `config_recentsComponentName`，SystemUI 用其中的包名查找系统级 Quickstep 服务。两者可以属于不同应用。PHK110 上已观察到独立 HOME 与原厂 Quickstep 同时工作，第三方替换仍待验证。

| 观察项 | 如何判断 |
| --- | --- |
| 组件配置 | `recents` 是框架资源的解析值，`framework` 是任务管理器当前采用的组件 |
| SystemUI 绑定 | `binding=connected` 需要代理已连接、服务已绑定、用户一致、意图包与代理组件一致。另查 `bound_component` 是否正好是目标 |
| 实际交互 | 进入最近任务，识别任务卡片，点按回到同一任务，再上滑回到原 HOME。探测命令不执行这些动作 |

## 在手机上查看

从 Release 下载文件名以 `-probe.zip` 结尾的模块，通过 KernelSU 或 Magisk 管理器安装。当前只在 PHK110 的 KernelSU 上验证了安装和不重启执行。管理器加载模块后，点「操作」可列出状态、系统服务和适配器。没有后台轮询、启动脚本、挂载内容或附带的启动器 APK。

以下命令在 Android 的 root shell 内运行。KernelSU 刚安装、尚未重启时会优先使用待生效目录。

```sh
m=/data/adb/modules/recentslab
[ ! -f /data/adb/modules_update/recentslab/ctl.sh ] || m=/data/adb/modules_update/recentslab
sh "$m/ctl.sh" probe
sh "$m/ctl.sh" list
sh "$m/ctl.sh" status
```

`probe` 只输出系统版本、构建、当前用户、HOME、最近任务和 Quickstep 状态。输出可重定向到自选文件。共享日志前请检查构建指纹和包名。读不到直接证据时保留 `unknown`。

默认选项是 `auto`。只有一个匹配项才会选中。没有匹配项时显示 `none`，多个候选时显示 `ambiguous`。在 PHK110 上可以执行下列命令。显式选择只把偏好保存在模块自己的 `selection` 文件里，更新或移除模块可能清除此偏好。

```sh
sh "$m/ctl.sh" select coloros16
sh "$m/ctl.sh" select auto
```

**手机回滚**　在管理器中移除 RecentsLab。若管理器显示待移除，可在下次正常启动后核对列表。探测版未改变 HOME、Recents 或权限，无需恢复默认应用。不要删除或停用原厂启动器。

## 背景和卡片由谁绘制

桌面应用可以自己画背景，系统最近任务可能显示 Android 的桌面壁纸。两者不同时，先检查壁纸来源。OmaLauncher 1.18.0 在「外观 → 背景」里提供[「用作 android 壁纸 + 系统颜色」](https://github.com/SimonSchubert/omalauncher/blob/v1.18.0/app/src/main/res/values-zh/strings_style.xml)。系统预览可直接退出。应用后可能影响系统配色，具体取决于 ROM。RecentsLab 不读写壁纸。

任务卡片的圆角、间距、标题和手势动画由具体 Quickstep 实现控制。仅切换组件不会自动继承桌面的主题。

## 开发适配器

| 目录 | 职责 |
| --- | --- |
| `module/core/probe.sh` | 可独立执行的 Android 系统探测 |
| `module/ctl.sh` | 枚举、匹配、选择、状态输出 |
| `module/adapters/*/profile` | 每个 ROM 与 Quickstep 提供方组合一份纯数据配置 |
| `module/lab.sh` | 只在实验包中包含，暂存和撤回单个资源覆盖 |
| `tools/build.py` | 生成探测包，按实验配置生成 Android 资源覆盖 |
| `lab/verify.py` | 限定云端模拟器和可恢复快照的交互验收 |

新增同类提供方时，复制一份适配目录并修改 `profile`。目录名是选择 ID。组件和服务都要填写完整包名与类名。每次执行都会重新枚举目录，配置不会作为 shell 脚本执行。探测版可以枚举实验配置，但没有切换载荷。替换实验目标需要重新构建覆盖并在快照上验证。不同 ROM 若需要新的检测或挂载机制，须扩展对应的兼容检查。单独改配置不能开放真机切换。

## 云端构建

```sh
python3 -B tools/build.py
```

只打包探测版时仅需 Python 3 标准库。产物在 `dist/`。实验版还需要 Android SDK Platform 36、Build Tools 36.0.0 和 JDK 17 或更高版本。设置 `ANDROID_HOME` 后运行以下命令。

```sh
python3 -B tools/build.py --lab
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest -v lab.test_verify
```

构建流程会为实验用 overlay 临时生成签名，构建结束即删除密钥。公开 Release 只提供验证过的探测包。实验 ZIP 只用于专门准备的可恢复 AVD，禁止刷入手机。

## 实现依据

- [Android 16 SystemUI 代理的绑定和状态字段](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/android16-qpr2-release/packages/SystemUI/src/com/android/systemui/LauncherProxyService.java)
- [AOSP RecentTasks 加载最近任务组件](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/services/core/java/com/android/server/wm/RecentTasks.java)
- [Android 资源覆盖与 OverlayConfig](https://source.android.com/docs/core/runtime/rros)
- [Lawnchair 16 的 Quickstep 实现](https://github.com/LawnchairLauncher/lawnchair/blob/16-dev/quickstep/AndroidManifest.xml)
- [KernelSU 模块结构](https://kernelsu.org/guide/module.html)
