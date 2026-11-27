# MultiChat 本地备份诊断 0.1.2测试版

报告格式4；Claude主链、内容块、项目及记忆结构规则绑定1.4.1测试版 / 20261028-import-ui-141。独立Windows EXE，无需Python或主程序；不启动MultiChat Archive，不读写归档库、登记或设置，不联网、不自动上传、不自动复制。

## 检测失败的Claude备份

1. 双击EXE，选Claude，再选择之前失败的同一个专用备份文件夹或原ZIP/JSON。ZIP无需先解压。不要选混放多个批次的总目录，也不要同时放ZIP和其解压副本，避免重复统计。
2. 等待脱敏报告。claude_checks分别显示读取、项目、记忆和内容阶段；blocked_by_unknown表示1.4.1主链解析得到未知块，incomplete表示检查未完成，不能据部分结果判整个备份。
3. 点“类型详情（仅本机）”，自动查看未知type名称、数量、主链/分支位置和字段JSON类型；不必手工翻原JSON。这里不显示正文或字段值，但类型/字段名称本身仍可能含私人信息，请自行查看。
4. 点“返回脱敏报告”，再“保存报告…”另存新JSON。报告必须放所选备份文件夹之外，不覆盖已有文件。先预览，再决定是否分享。

## 本机详情与脱敏报告

类型详情只在内存/本机窗口显示，不写入JSON，不自动复制或发送。查看详情时保存按钮停用，返回脱敏报告后才能保存。用户可自行确认、选择和处理需提供的类型名；工具不会替用户上传。

共享报告只含固定白名单：类型类别、计数、数字位置、已知字段JSON类型、阶段状态和固定基准ID。正文、标题、账号/姓名/ID值、原文件名/路径、下载链接、未知type原文、动态字段名均不进入报告，也不生成输入或未知值哈希。最终审计拒绝任意新增键或字符串。

本机最多显示64个未知类型组，每组32字段、名称160字符，控制字符转义，不显示字段值。脱敏报告每文件最多64组及50数字位置，超出组的块仍计入总数和unlisted_unknown_blocks，不当成不存在。groups使用数字组号，实际类型对应关系仅本机可见。

## 主链和当前阻断

content_analysis区分unknown_all、unknown_main、unknown_branch和unknown_unclassified；blocking_unknown来自与1.4.1相同的内容规范化函数，不把所有other都算阻断。数字位置含文件/对话/消息/块编号，不含真实ID。

selection_counts标明selected、fallback_all或unavailable，沿用1.4.1最后根/最后子节点及全量回退规则。对可能无限循环的异常关系，本工具终止并标记CLAUDE_CHAIN_UNAVAILABLE，不擅自选链或当可忽略分支。INVALID_CLAUDE_CONTENT表示规范化失败，不能只看未知块总数判断阶段。

UNKNOWN_CLAUDE_MAIN_BLOCK表示主链未知块；UNKNOWN_CLAUDE_BRANCH_BLOCK仅表示未选分支存在未知块，不代表它正阻止当前导入；UNKNOWN_CLAUDE_UNCLASSIFIED_BLOCK表示位置归属未定。项目/记忆可同时有问题，各阶段结论独立保留。

projects/memories/content可为not_examined、supported_structure、rejected_structure、blocked_by_unknown、incomplete；read_status为read_completed或incomplete。它们是分阶段检查，不是整份备份完整导入成功的保证。

## 兼容范围

0.1.2覆盖根projects.json及项目数组/文档类型，按1.4.1支持的旧记忆数组/旧字段及profile/areas/people/topics分类路径检查，不再把已支持布局一概报不兼容。Grok的human/ASSISTANT/assistant按现版角色接受，但Grok仍仅做原有局部结构/角色检查，不是完整祖先链或资产导入模拟。

这是只读的选中JSON结构/内容兼容诊断，不写附件、备份、归档、日志，不忽略未知块换取导入成功。主程序的清单批次优先级、账号选择、重复资料合并、附件落盘和事务提交不在完整模拟范围内；目录统计所有识别文件，重复副本不等于唯一资料数。具体兼容修法仍须确认类型/语义后决定，最终须在主程序用ASUS同份原件复测。

仅遍历所选目录；拒绝链接/重解析点及网络位置，不读取父目录内容。ZIP只读所选平台相关JSON并校验这些成员CRC，不解压到磁盘，不读取忽略的认证/账号/资产文件。限制：单JSON128MiB、累计256MiB、2000 JSON/20000条目、深度7。UTF-8/BOM支持；重复键、NaN拒绝。触发限额标记读取不完整，不扩大扫描范围。

主链/内容/项目/记忆只读函数从交付1.4.1源码生成，baseline_manifest记录来源，构建/测试核对AST与哈希；工具、报告、兼容基准和库schema独立。旧0.1.1/格式2和路径辅助保持。CLI只保存脱敏报告，没有导出原始类型详情的开关。
