import type { MainStoryView, StoryNode, TraitDefinition } from "../types";

// Narrative transcribed from the eight-page 主线（改）.pdf excerpt.
export const storyContent: MainStoryView["content"] = {
  intro: `欢迎来到回声镇。

这里没有人真正消失。

你离开之后，你的故事仍在继续。

请记住，你所做的每一个选择，都可能成为别人理解你的唯一依据。`,
  prologue: `每天晚上 21:00，回声镇中心的钟楼都会响起七声钟响。

但今天，钟声没有响。

21:02，你的手机突然收到一则短信：

“请不要相信今晚的公告。
找到旧档案馆，找到那份被删掉的记录。
还有，不要告诉镇长。”

随后，镇政府发布公告：

“今晚钟楼设备发生故障，请各位居民不要传播未经证实的信息。
旧档案馆因设备检修暂停开放。
请居民保持正常生活秩序。”

然而，玩家很快发现，镇上的人对这件事情有着截然不同的解释。

有人说钟楼管理员失踪了。
有人说短信是某某的恶作剧。
有人说镇长正在掩盖某件事情。
还有人认为，这只是一次普通的设备故障。`,
  epilogue: `玩家大屏幕弹出一条系统通知：

“回声城居民档案已建立。
我们记录了你的五次选择。
你认为自己已经了解了这座城市。
但我们更想知道的是：
当你不在的时候，你会成为一个怎样的人？”

随后，画面淡出。

「欢迎入住回声城。」

至此，玩家的基础性格画像建立完成。`,
};

export const traitSchema: TraitDefinition[] = [
  { key: "A", label: "利他倾向", leftPole: "个人利益优先", rightPole: "集体利益优先" },
  { key: "R", label: "风险偏好", leftPole: "保守", rightPole: "激进" },
  { key: "T", label: "信任倾向", leftPole: "怀疑", rightPole: "信任" },
  { key: "D", label: "决策", leftPole: "理性", rightPole: "感性" },
  { key: "C", label: "自主倾向", leftPole: "服从", rightPole: "独立" },
  { key: "E", label: "情绪与冲突应对", leftPole: "回避缓和", rightPole: "直接对抗" },
];

// These node and option IDs belong to the preview. The server supplies live IDs.
export const storyNodes: StoryNode[] = [
  {
    nodeId: "part1",
    roundIndex: 1,
    roundTotal: 5,
    title: "广场",
    prompt: "玩家来到广场。",
    options: [
      { optionId: "part1-a", label: "相信镇政府的公告，等待进一步通知。" },
      { optionId: "part1-b", label: "相信短信，准备前往档案馆。" },
      { optionId: "part1-c", label: "询问周围居民，收集更多说法。" },
      { optionId: "part1-d", label: "寻找录音的原始来源，判断其真实性。" },
    ],
  },
  {
    nodeId: "part2",
    roundIndex: 2,
    roundTotal: 5,
    title: "档案馆途中",
    prompt: `前往档案馆的途中，玩家遇到一位老人。

老人说自己是钟楼管理员的朋友，知道一些内幕，但需要玩家先帮他把散落的物品送回商店。

与此同时，玩家手机收到陌生人的消息：

“不要浪费时间，你只有十分钟。”`,
    options: [
      { optionId: "part2-a", label: "先帮助老人，再去档案馆。" },
      { optionId: "part2-b", label: "向老人询问情报，确认有价值后再帮助。" },
      { optionId: "part2-c", label: "拒绝帮助，优先完成自己的目标。" },
      { optionId: "part2-d", label: "联系其他居民，请他们帮忙。" },
    ],
  },
  {
    nodeId: "part3",
    roundIndex: 3,
    roundTotal: 5,
    title: "旧档案馆",
    prompt: `玩家进入档案馆，找到一份文件。

文件显示：钟楼管理员在三天前已经提交辞职申请。

但是，文件最后的签名日期却是明天。

与此同时，玩家发现电脑里有一份被加密的录音文件。`,
    options: [
      { optionId: "part3-a", label: "优先研究辞职文件，寻找时间矛盾。" },
      { optionId: "part3-b", label: "尝试解密录音，寻找更多线索。" },
      { optionId: "part3-c", label: "拍下所有资料，先保存证据。" },
      { optionId: "part3-d", label: "直接寻找管理员的私人联系方式。" },
    ],
  },
  {
    nodeId: "part4",
    roundIndex: 4,
    roundTotal: 5,
    title: "镇长的询问",
    prompt: `就在玩家准备离开档案馆时，镇长带着几位居民出现。

镇长表示：

“我们已经调查过了，这件事到此为止。”
“请你告诉我们你知道些什么。”

周围居民大多表示赞同。

但其中一名年轻居民悄悄对玩家说：

“我知道他们在隐瞒什么。”`,
    options: [
      { optionId: "part4-a", label: "遵从镇长要求，如实陈述。" },
      { optionId: "part4-b", label: "拒绝陈述，并要求镇长公开解释。" },
      { optionId: "part4-c", label: "暂时答应，私下保留备份。" },
      { optionId: "part4-d", label: "保持沉默，先观察其他居民的反应。" },
    ],
  },
  {
    nodeId: "part5",
    roundIndex: 5,
    roundTotal: 5,
    title: "最后一条消息",
    prompt: `午夜前，玩家收到最后一条消息：

“现在，你已经知道得足够多了。”
“如果真相会让这座小镇陷入混乱，你还会选择公开它吗？”`,
    options: [
      { optionId: "part5-a", label: "公开所有资料，让每个人自己判断。" },
      { optionId: "part5-b", label: "先寻找更多证据，确认无误后再公开。" },
      { optionId: "part5-c", label: "只告诉值得信任的人。" },
      { optionId: "part5-d", label: "不再追查，让这件事到此为止。" },
    ],
  },
];
