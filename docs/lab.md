# 云端实验与回滚

## 适用环境

普通 SDK 镜像可运行只读探测。完整切换需要一台专用的云端 Android 16 AVD，以下条件必须同时成立。

- 使用 `ranchu` 或 `goldfish`，API 36，`userdebug` 或 `eng`，允许 `adb root`。SELinux 保持 Enforcing。
- 用户 0 已解锁，手机竖屏，手势导航开启。快照里已有独立 HOME、原厂 Quickstep 和另一套真实 Quickstep。不要在验收过程中改 HOME。
- 候选是已核对来源、权限和系统接口兼容性的预置 priv-app。以原厂 Launcher3 为例，可用带 Quickstep 的 Lawnchair 16，包名须与配置一致。另一个配置供原厂提供者不是 Launcher3 的镜像测试。模块不下载、安装或提权任何第三方应用。
- 镜像已预置支持 systemless product 挂载的模块管理器和本项目的实验包，模块已加载且未暂存覆盖。没有冲突的 `/product/overlay/config/config.xml`。系统有自身的资源策略时，如实记录拒绝，禁止改系统分区或替换系统策略。
- 已存在可恢复的具名快照，且接受丢弃这台临时 AVD 的当前状态。不要使用真机、日常环境或包含个人数据的镜像。

## 验收

在镜像满足前置条件时运行。将序列号和快照名替换为实际值。输出目录必须尚不存在。

```sh
python3 -B lab/verify.py --serial emulator-5554 --snapshot clean36 \\
  --stock com.android.launcher3/com.android.quickstep.RecentsActivity \\
  --target app.lawnchair/com.android.quickstep.RecentsActivity \\
  --adapter auto --out evidence/clean36-run
```

可将 `auto` 换为指定 ID，例如 `aosp36-lawnchair`。目录中保留 `report.json`、探测输出、截图、任务 ID 和界面树。截图和 UI 树只适合留在隔离的实验环境。

1. 先校验 AVD 名称、构建、用户、SELinux 和快照列表。加载快照，写入一次性空目录，再加载同一快照并确认目录消失。
2. 记录 HOME、资源值、框架组件和 SystemUI 绑定。打开设置，上滑悬停，找出中央任务卡片。点击后核对返回的 Activity 和任务 ID，再上滑验证 HOME。缺少可识别卡片时停止。
3. 在用户指定目标与候选唯一对应时，验证程序为本次启动写入一次性快照标记。模块消费标记，保存基线，校验覆盖文件，并将单个静态资源覆盖暂存到模块自己的 `system/product/overlay/`。标记帮助防止误操作，实际恢复证据来自宿主机。
4. 只重启该测试 AVD，再查同一组证据。只有资源与框架均采用新目标、SystemUI 绑定到它且手势测试通过，才算启用成功。脚本不注入 HOME 键，也不直接启动 RecentsActivity。
5. 创建模块管理器识别的 `disable` 标记，重启同一 AVD，再查原厂组件、绑定、任务切换和 HOME。最后单独载入干净快照，核对基线。两条恢复路径的结果分别保存，快照恢复不能替代禁用验证。

## 故障恢复

若实验尚未重启，执行 `sh /data/adb/modules/recentslab/ctl.sh rollback` 撤回暂存。若覆盖已经加载，先在管理器中禁用或移除本模块，再重启实验 AVD，检查原厂 Recents、HOME 和绑定。仅禁用后再次开启可能重新加载上次的覆盖，重新启用前应先撤回暂存。

若 AVD 启动失败或 SystemUI 不可用，从宿主机对**同一台测试 AVD**加载预先验证过的快照。

```sh
adb -s emulator-5554 emu avd snapshot load clean36
adb -s emulator-5554 shell sh -s < module/core/probe.sh
```

若恢复也失败，丢弃该临时测试镜像。不要扩大权限、关闭 SELinux 或改写只读分区。没有实测通过的 ROM 继续只读。
