# AlphaEvolve：AI能自己发明算法了，数学家要失业了吗？

## Sources

**Positive/supportive:**
- Google DeepMind Official Blog [AlphaEvolve: A Gemini-powered coding agent] 2025-05-14 - AlphaEvolve发现4x4复数矩阵乘法新算法，超越Strassen 1969年纪录
- MIT Technology Review [Google DeepMind's new AI agent cracks real-world problems] 2025-05-14 - AlphaEvolve在67个数学问题上重发现或改进了多个已知最优解
- New Scientist [Mathematicians say Google's AI tools are supercharging their research] 2025-05 - 菲尔兹奖得主Terence Tao评价AlphaEvolve"比单个数学家快得多"
- Google Research Blog [AI as a research partner] 2025-05 - AlphaEvolve加速Gemini训练23%，节省全球计算资源0.7%

**Negative/critical:**
- Implicator AI [DeepMind AlphaEvolve Scales Math Search, Proofs Need Humans] 2025-05 - 仅能处理可自动验证的问题，无法生成完整数学证明
- ArXiv paper analysis [AlphaEvolve limitations] - 适用范围限于优化问题，无法解决开放式研究问题
- MIT Technology Review commentary - 人类仍需验证和证明，"机器提议，人类裁决"模式未变
- AI Wire [Can AlphaEvolve Change How We Solve Problems?] 2025-05-27 - 对特定实例的解可能无法泛化到通用数学定理

**Neutral/background:**
- ArXiv:2506.13131 [AlphaEvolve: A coding agent for scientific discovery] 2025-06 - 技术论文详述进化式编码代理架构
- Google Cloud Blog [AlphaEvolve on Google Cloud] 2025-05 - 企业级应用场景说明

---

## 口播稿

**【Scene 1 - Hook开场】**

5月14号，谷歌DeepMind扔出了一枚重磅炸弹。他们发布了一个叫AlphaEvolve的AI系统，这个AI能干什么？它能自己写代码、自己改算法，还能发现数学家56年都没找到的更优解法。第一个问题来了：这到底是一次真正的科学突破，还是又一次AI炒作？第二个问题更扎心：如果AI能自己发明算法了，数学家们是不是要准备简历更新了？今天这期节目，我就把这件事拆开，说清楚它到底厉害在哪，又有哪些坑被有意无意地忽略了。

**【Scene 2 - 技术原理】**

先别急着下结论，得先搞明白AlphaEvolve到底是个什么东西。简单说，它本质上是个会进化的编程助手——名字听着唬人，其实逻辑不复杂。它把大语言模型和自动化评估器绑在一起，Gemini Flash负责撒网找思路，Gemini Pro负责深度打磨，然后用一套进化算法不断筛选、变异、优化。最聪明的设计在于：它不是让AI瞎猜，而是每个候选方案都必须跑一遍验证，对的留下，错的淘汰。这就像给AI配了一个永不疲倦的实验助手，确保它不会一本正经地胡说八道。这套流程的核心突破，是把"灵感生成"和"结果验证"闭环了。

**【Scene 3 - 实际成就】**

那它到底干成了什么实事？三件事最值得说。第一，也是最出圈的——矩阵乘法。AlphaEvolve找到了4x4复数矩阵乘法的新算法，只需要48次标量乘法，打破了德国数学家Strassen 1969年创下的纪录，56年来第一次有人改进这个边界。这是纯数学层面的突破。第二，谷歌拿它来优化自家基础设施，结果数据中心调度效率提升，硬生生省下了全球0.7%的计算资源；Gemini的训练速度也因此快了23%。这是工程落地层面的收益。第三，它还在67个数学和计算机科学问题上做了测试，大部分时候能匹配人类已知的最优解，有些地方还能再往前推一步。听起来确实很强，但接下来的这部分，谷歌官方和媒体都在淡化——

**【Scene 4 - 局限与质疑】**

但是，吹捧到此为止。首先，AlphaEvolve有个致命前提：它只能解决"能自动验证"的问题。什么意思？就是必须有明确的评分标准，比如"算得对不对"、"跑得快不快"。一旦遇到开放式问题，比如"黎曼猜想是不是真的"，它就束手无策，因为没人知道正确答案长什么样。其次，它能找到"构造"，但不会写"证明"。数学不是实验科学，光找到一个解法还不够，你得证明它对所有情况都成立。菲尔兹奖得主Terence Tao用AlphaEvolve做辅助，但最后的证明还是他自己写的。第三点最实在：它解决的问题里，很多改进幅度其实很 modest，只有部分案例有突破性的提升。

**【Scene 5 - 人机协作新模式】**

说到这里，真正有意思的结论才浮现出来。AlphaEvolve不是来抢数学家饭碗的，它更像是一个"超大规模试错机"。以前数学家靠直觉和经验在脑袋里推演，现在AI可以在几小时内跑完人类几年的穷举。Terence Tao的原话是："它比单个数学家快得多，而且让我们有机会以前所未有的规模做数学。"这是一种新的人机协作模式——AI负责在海量可能性里捞出候选方案，人类负责验证、证明、理解背后的原理。"机器提议，人类裁决"，这个分工可能会成为未来科研的常态。

**【Scene 6 - 行业影响与展望】**

往更长远的角度看，这件事的意义可能不在于它今天能解决什么问题，而在于它打开了一扇门。制药、材料科学、物流优化、芯片设计，这些领域都有大量"可以自动验证"的优化问题。谷歌已经在用AlphaEvolve设计下一代TPU芯片的电路，这说明它不只是实验室玩具。但反过来，我们也得保持清醒：它解决不了数学里的核心难题——那些需要深刻洞察和创造性证明的问题，到头来还得靠人。AI是放大镜，不是替代品。

**【Scene 7 - 结尾】**

好，最后总结我的判断。AlphaEvolve确实是一次重要进展，尤其在"把AI和自动化验证闭环"这个工程思路上，它走通了一条新路。但它不是数学家的终结者，而是一个新工具。就像望远镜没有取代天文学家，而是让他们看得更远。真正的问题是：当AI能帮我们看得更远、试得更多，我们准备好驾驭这种能力了吗？这期节目就到这儿，感谢大家的观看。如果你觉得有价值，欢迎点赞、转发、关注，我们下期再见。
