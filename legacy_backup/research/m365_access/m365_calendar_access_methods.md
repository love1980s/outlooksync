# Microsoft 365/Outlook 日历数据获取技术路径深度对比与实施蓝图

## 引言与执行摘要:问题定义与研究范围

在企业数字化协作与业务编排中,日历数据不仅承载个人与团队的日程安排,更成为跨系统编排、工作流触发与合规审计的关键数据面。企业常见的集成诉求包括:从业务系统发起或同步会议与资源预订;在外部系统生成与Outlook一致的时间视图;对敏感事件进行基于角色的屏蔽与管控;以及在运维侧实现低延迟、高一致性的事件分发与对账。

本研究聚焦三条主流技术路径:云端 Microsoft Graph API、服务器端 Exchange Web Services(EWS)与本地客户端访问路径(Outlook Interop/Office.js)。围绕认证、权限、实施复杂度、数据完整性、实时同步能力、企业网络限制兼容性与成本等维度,进行系统对比与策略建议,并在企业IT限制(Firewall/Proxy、TLS检查、租户限制、Zero Trust)环境下提出可落地的架构与合规控制。

核心结论概览如下:

- 面向组织范围的后端服务或跨系统编排,Microsoft Graph API在现代认证、权限粒度与Webhook驱动的近实时事件流方面更具战略优势,且对混合部署(Exchange Online 与本地Exchange并存的混合云)具备良好兼容性[^4][^9][^10]。
- 面向传统本地部署的深度集成,尤其是需要委托(Delegate)访问、Exchange 模拟(Impersonation)与仅本地可用服务器端配置(如虚拟目录、限制策略),EWS仍具备不可替代的适配性;但其认证方式在不同部署有显著差异,管理员权限边界更窄[^5][^6][^19]。
- 面向用户上下文增强与内嵌体验,Office.js 加载项以Web技术提供轻量与跨平台能力,权限模型清晰(受限/读取项目/读写项目/读写邮箱),但功能边界与要求集版本差异明显,且不适合作为服务端批量集成的基础;“新 Outlook for Windows(Monarch)”对COM自动化支持的变化进一步削弱了Interop在未来的可取性[^1][^2][^3][^7][^8][^21]。
- 在企业网络限制环境下,Graph 的互联网直连与租户限制(Tenant Restrictions)存在天然张力;需要代理基础设施具备TLS中断与检查能力,并对现代认证与必要的登录端点放行。相较而言,EWS的内部服务调用更易纳入内网安全域的统一管控[^9][^10][^20]。
- 成本与计量方面,Graph 大规模批量数据复制场景可评估 Microsoft Graph Data Connect 的按量计费,常规Graph API调用一般不另行计费;若调用Metered API(如Teams导出类),需通过Azure订阅关联与计量管理进行成本治理[^11][^12][^13]。
- 综合选型建议:优先采用Graph用于云优先与混合架构的用户/系统事件编排;在本地深度集成与委托/模拟场景采用EWS;在用户增强与内嵌场景采用Office.js。三者可在架构中并存并通过事件驱动模式协同,从而兼顾云端能力与本地控制[^4][^5][^1][^15]。

## 方法论与评估框架

为形成可执行的选型与路线图,本研究从以下维度建立评估框架:

- 认证与授权:是否支持现代认证(OAuth 2.0/OpenID Connect)、委托(Delegated)与应用(Application)权限形态;是否需要或支持管理员同意(Admin Consent);是否支持个人Microsoft账户。
- 权限粒度与可见性:对日历资源的读/写能力、共享/委托访问边界;对扩展属性(body/attachments/extensions)、在线会议(OnlineMeetings)、地点/房间(Places)的支持。
- 实施与运维复杂度:开发难度、部署渠道、依赖平台与网络路径;在高可用、可观测性与合规方面的开销。
- 数据完整性与范围:跨邮箱/共享/委托日历、扩展属性、周期性事件与会中在线会议的覆盖。
- 实时同步能力:轮询、Webhook/变更通知的延迟与一致性;订阅生命周期、客户端状态与失败重试策略。
- 企业网络限制兼容性:在Firewall/Proxy、TLS检查、租户限制(仅允许特定Entra租户)、Zero Trust策略下的可达性与绕行能力。
- 成本与计量:按流量计费(Metered)、批量复制服务(Data Connect)的费用模型;EWS与Interop在既有许可下的潜在成本影响。
- 可观测性与SLA:端到端监测、审计与告警的工程实践;故障恢复与过期订阅的治理。

数据来源以 Microsoft Learn/GitHub 官方文档为主,并结合社区问答与实践案例。所有事实性结论均在文末“参考文献”中提供出处;对于官方未明确量化的指标,本研究在“信息差距”部分予以标注。

为便于理解,以下表格定义各评估维度的判定标准与量化方式。

表1:评估维度与判定标准定义表

| 维度 | 判定标准 | 量化方式 |
|---|---|---|
| 认证与授权 | 支持OAuth/OIDC、委托/应用权限、管理员同意、个人账户支持 | 枚举支持的认证形态与管理要求 |
| 权限粒度 | 日历读写、共享/委托、扩展属性、地点/在线会议 | 对应权限枚举与边界说明 |
| 实施复杂度 | 开发工作量、部署渠道、网络路径依赖 | 评级(低/中/高)并给出理由 |
| 数据完整性 | 资源覆盖面与属性级别 | 枚举可访问/不可访问的数据面 |
| 实时同步 | 订阅能力、延迟目标、生命周期管理 | 能力矩阵+失效处理策略 |
| 网络限制兼容性 | 代理/TLS中断、租户限制、零信任适配度 | 必需端点与策略适配说明 |
| 成本与计量 | Metered/按量计费/批量复制成本影响 | 计量适用性与控制手段 |
| 可观测性与SLA | 指标、日志、审计、告警与恢复机制 | 监测方案与治理策略 |

## 技术方案详解与证据

### Microsoft Graph API(云端API访问)

Microsoft Graph 通过统一的REST端点提供对Microsoft 365资源的访问能力,日历资源位于“/v1.0/me/events”或“/v1.0/users/{id}/events”等路径,覆盖创建、读取、更新、取消与删除等操作,并支持周期性事件、扩展属性与相关联机会议的读取(需相应权限)[^4]。在权限模型上,Graph区分委托权限(代表用户)与应用权限(应用自身),并提供细粒度的日历与相关资源权限,如Calendars.Read、Calendars.ReadBasic、Calendars.ReadWrite,以及OnlineMeetings与Places等;管理员可通过应用访问策略(Application Access Policy)将应用可访问的邮箱限定在特定集合,从而避免“组织范围默认全访问”的风险[^14]。

实时同步方面,Graph 提供变更通知(Webhook)模式,订阅日历事件资源后,Microsoft Graph 在发生创建、更新、删除时向指定回调端点推送通知。为保障系统弹性,Graph 实施了订阅过期与刷新机制;同时,端点需要在约定时限内响应验证令牌与通知确认,确保消息交付的可靠性与低延迟[^15][^16][^17]。在企业防火墙与代理场景中,组织可以使用Azure Firewall的FQDN/服务标签保护Office 365工作负载,并通过代理基础设施对TLS进行检查,但前提是代理需要支持现代认证与必要登录端点的放行;这与租户限制(Tenant Restrictions)策略在控制用户只能访问批准租户方面形成互补[^9][^10]。

成本与计量层面,常规Graph API调用一般不另行计费;若使用特定Metered API(例如Teams导出类能力),需要将应用关联到活动的Azure订阅并进行用量计量与成本治理。面向大规模批量数据复制与分析的场景,可选用 Microsoft Graph Data Connect,按对象提取量计费,采用“每1000个对象”的阶梯价格,便于结合业务规模评估预算与性能[^11][^12][^13]。

表2:Microsoft Graph 日历相关权限映射表

| 权限 | 类型 | 管理员同意 | 个人账户支持 | 范围与描述 |
|---|---|---|---|---|
| Calendars.Read | Delegated/Application | Application需 | 是 | 读取用户日历中的事件(应用权限可读所有邮箱)[^14] |
| Calendars.Read.Shared | Delegated | 否 | 是 | 读取用户及共享日历(委托与共享访问)[^14] |
| Calendars.ReadBasic | Delegated | 否 | 是 | 读取事件基本信息(不含body/attachments/extensions)[^14] |
| Calendars.ReadBasic.All | Application | 是 | 不适用 | 读取所有邮箱中的基本信息[^14] |
| Calendars.ReadWrite | Delegated/Application | Application需 | 是 | 对用户日历事件进行CRUD;应用权限可对所有邮箱进行读写[^14] |
| Calendars.ReadWrite.Shared | Delegated | 否 | 是 | 对用户有权访问的共享/委托日历进行CRUD[^14] |
| OnlineMeetings.Read / ReadWrite | Delegated/Application | Application需 | 视情况 | 读取/读写在线会议详情[^14] |
| Place.Read.All | Application | 是 | 不适用 | 读取公司地点(会议室与房间列表)用于事件安排[^14] |

表3:实时同步机制矩阵(Graph 与对比项)

| 机制 | 能力与约束 | 生命周期管理 | 失效处理 |
|---|---|---|---|
| Graph Webhook 变更通知 | 近实时推送,支持事件创建/更新/删除;端点需验证令牌并在时限内响应 | 订阅存在过期,需周期性刷新 | 重试与回退策略(官方模式指南),与轮询结合作为兜底[^15][^16][^17] |
| EWS 轮询(对比) | 传统拉取模式,依赖客户端轮询间隔与服务器节流 | 由客户端控制频率 | 受限于轮询间隔与服务器策略,延迟不可控 |
| Office.js 事件驱动(对比) | 依赖客户端上下文与加载项要求集,无服务端订阅 | 随客户端版本与要求集 | 能力受限于客户端与清单权限[^1][^2] |

上述权限与同步能力映射为后续选型提供量化基准。对于共享/委托与扩展属性边界,管理员同意与策略限制(如应用访问策略)是防止“过度访问”的关键控制点[^14]。

### Exchange Web Services(服务器端访问)

Exchange Web Services(EWS)提供对Exchange邮箱的服务器端访问能力,包括日历事件的CRUD、委托管理、文件夹权限与服务配置读取等。其认证方式因部署而异:在Exchange Online 支持OAuth 2.0;在本地Exchange支持NTLM;基本认证已被弃用与不再推荐。不同部署下管理员可控的服务器端设置也存在差异,例如虚拟目录、自动发现、限制设置等通常仅在本地可用;Exchange Online 下管理员权限边界更窄[^5]。

在委托访问上,EWS提供完整的代理访问模型,允许以委派身份对日历进行读取与写入,并可管理委托关系(增删改查);同时支持通过Exchange 模拟(Impersonation)进行中间层访问,满足服务侧对用户邮箱的受控操作需求[^19][^5]。数据完整性方面,EWS在服务器端配置与委托/模拟配合下可实现稳定的日历访问,但租户共享政策(Sharing Policies)对跨租户或外部日历共享能力形成政策边界,需要与合规策略一致配置[^18]。

表4:EWS 认证方式与部署差异矩阵

| 部署 | 支持认证 | 安全要求 | 管理员控制点 |
|---|---|---|---|
| Exchange Online | OAuth 2.0(现代认证) | HTTPS 加密 | 委托管理、模拟、用户代理筛选、合规策略等可用;虚拟目录/自动发现/限制设置不可用[^5][^6] |
| 本地 Exchange | NTLM(传统认证) | 支持HTTP但推荐HTTPS | 可配置虚拟目录、自动发现、限制设置;管理员拥有更细粒度的服务器端控制[^5][^6] |
| 基本认证 | 不推荐/弃用 | 低 | 不建议用于任何生产场景[^5] |

在混合部署中,云端与本地的差异将直接影响客户端与服务端的架构决策:例如需要在中间层进行模拟以完成组织范围的邮箱访问,或通过共享政策对跨租户访问做合规限制[^5][^18]。

### Outlook Interop / Office.js(本地客户端访问)

Outlook Interop(基于COM的互操作)历史上面向桌面Outlook提供丰富的自动化能力,适合单机脚本化或增强型客户端扩展。然而,“新 Outlook for Windows(Monarch)”对COM自动化与VBA支持的重大变化,导致Interop在未来的客户端兼容性与可维护性显著下降;在企业大规模部署中,该路径风险上升,应当谨慎评估[^7][^8]。

Office.js 加载项采用Web技术栈(HTML/JS),通过Office.js库与邮箱要求集(Mailbox requirement sets)提供跨平台能力与更佳的部署可控性。其权限模型明确分为“受限”“读取项目”“读写项目”“读写邮箱”四个级别,外接程序的可见性与可用API受清单要求集版本控制;此外,Office.js API以Mailbox对象为核心,支持对邮件与日历项目进行上下文访问与操作,但服务端批量访问能力有限,更适合用户增强与内嵌体验[^1][^2][^3]。

表5:Office.js 权限级别矩阵

| 权限级别 | 能力范围 | 典型适用场景 |
|---|---|---|
| 受限 | 最低能力访问 | 基础功能验证与轻量场景[^2] |
| 读取项目 | 读取邮件/日历项目 | 只读增强,信息展示[^2] |
| 读写项目 | 读取与修改项目 | 轻量编排,如草稿与会话增强[^2] |
| 读写邮箱 | 对邮箱进行完全读写访问 | 高权限增强与深度集成(需审慎合规)[^2] |

综合而言,Interop适合桌面增强与脚本化操作,而Office.js更适合用户上下文增强与跨平台内嵌;两者均不建议作为服务端批量集成的核心路径。鉴于“新 Outlook”的客户端策略,Interop的长期风险尤其需要关注[^7][^8][^21]。

## 企业IT限制环境下的可行性与网络考量

企业网络与安全策略对集成路径的可达性与合规性具有决定性影响。租户限制(Tenant Restrictions)通过HTTP头注入控制用户只能访问批准的Microsoft Entra租户资源,前提是代理基础设施能够进行TLS中断与检查,并对登录端点(如login.microsoftonline.com)进行策略放行。这一机制在提升安全性的同时,也对云端API直连提出了更高要求[^10]。

在Firewall/Proxy场景下,Azure Firewall提供了保护Office 365工作负载的参考策略,结合服务标签与FQDN标签实现对必要端点的放行;若实施TLS检查,则需要代理与客户端均支持现代认证,以避免传统认证被绕过或无法完成OAuth流程的风险[^9]。此外,Zero Trust策略强调对身份、设备与工作负载的联合治理,建议将应用访问策略(如Graph的Application Access Policy)纳入访问控制闭环,确保“最小权限”与“按需可见”[^10]。

表6:网络连通性需求与策略映射表

| 访问路径 | 关键端点 | 防火墙/代理策略 | TLS检查 | 适配度 |
|---|---|---|---|---|
| Graph API(互联网直连) | login.microsoftonline.com、graph.microsoft.com | 放行必要端点,结合租户限制控制访问范围 | 若代理实施TLS检查,需支持现代认证与令牌传递 | 中(取决于租户限制与代理能力)[^9][^10] |
| EWS(服务器端) | 内部EWS端点/虚拟目录 | 内网统一放行与审计,最小暴露面 | 内网TLS检查可选,需与服务器配置一致 | 高(本地控制能力强)[^5][^6] |
| Office.js(客户端加载) | appsforoffice.microsoft.com(Office.js CDN) | 允许外接程序加载所需的CDN与资源 | 受客户端策略与代理影响,需确保清单加载完整 | 中(版本与要求集差异需验证)[^1][^3] |

在高安全企业环境中,建议优先采用EWS进行内部服务集成、Graph用于云端API但配合租户限制与代理TLS检查策略,以及通过Office.js加载项为用户提供原生增强体验,从而实现安全与体验的平衡[^9][^10]。

## 综合对比矩阵与关键差异

为帮助架构师与IT负责人快速决策,以下对三种方案进行多维对比。

表7:三方案综合对比矩阵

| 维度 | Graph API | EWS | Outlook Interop / Office.js |
|---|---|---|---|
| 认证 | OAuth/OIDC;委托/应用权限;Admin Consent | Exchange Online OAuth;本地NTLM;基本弃用 | 客户端上下文与现代认证支持(加载项),无服务端OAuth[^5][^1] |
| 权限粒度 | Calendars.*、OnlineMeetings、Places等细粒度控制,可策略限定邮箱范围 | 委托/模拟能力强,受共享政策与服务器设置约束 | 外接程序权限分级清晰,适合用户增强[^14][^18][^2] |
| 实施复杂度 | 中:需应用注册、权限授予、网络可达性 | 中-高:本地配置与委托/模拟管理 | 中:需适配客户端版本与要求集,部署可控[^5][^1][^3] |
| 数据完整性 | 支持事件CRUD、周期性、扩展属性、在线会议读取;共享/委托可由权限控制 | 服务器端稳定访问,受委托与政策边界影响 | 客户端上下文,批量与后台能力有限[^4][^18][^2] |
| 同步能力 | Webhook近实时,订阅生命周期管理+轮询兜底 | 轮询为主,延迟由轮询策略决定 | 事件驱动受客户端能力与要求集限制[^15][^17][^1] |
| 网络兼容 | 需代理与租户限制协同;现代认证要求高 | 内网可达性强,适合统一安全策略 | 依赖客户端环境与CDN可达性[^9][^10][^1] |
| 成本/计量 | 常规不计费;Metered需关联订阅;Data Connect按对象计费 | 主要受既有许可与运维影响 | 主要为部署与运维成本[^11][^12][^13][^22][^23] |

## 成本与许可影响

在成本与许可层面,Graph 的常规API调用不另行计费,但一旦调用Metered API,需要将应用与Azure订阅关联并进行计量管理与成本监控。对于需要面向大规模分析与数据复制的场景,Microsoft Graph Data Connect 采用按对象提取的计费模式,价格按“每1000个对象”估算,便于结合对象量与频次进行预算评估[^11][^12][^13]。

对于EWS而言,成本主要体现在运维与许可维度:若组织使用本地Exchange Server(含Subscription Edition,SE),需要评估服务器许可证与客户端访问许可证(CAL)的组合,以及标准版CAL与企业版CAL的功能差异与合规需求;这些许可与功能可能影响可用能力与合规治理边界(例如存档、信息保护与DLP),进而间接影响集成设计的选型与实施范围[^22][^23]。

Office.js加载项的成本主要来自开发与运维,无需额外许可;但在不同客户端版本与要求集上的适配成本需要在部署前进行评估与验证[^1][^2]。

表8:成本影响汇总表

| 方案 | 成本类型 | 计费机制 | 控制手段 | 备注 |
|---|---|---|---|---|
| Graph API(常规) | 运行成本 | 一般不计费 | 权限最小化、订阅刷新策略 | 非Metered场景[^12] |
| Graph(Metered) | 运行成本 | 关联Azure订阅按量计费 | 成本监控、阈值告警、调用优化 | 仅部分端点计费[^11] |
| Graph Data Connect | 运行成本 | 每1000对象计费 | 批量复制范围控制、采样与估算 | 适配大规模复制[^13] |
| EWS(本地Exchange) | 许可与运维 | 服务器与CAL许可组合 | 规划服务器与CAL层级、运维治理 | SE与功能差异影响范围[^22][^23] |
| Office.js | 研发与运维 | 无许可费 | 要求集适配与版本管理 | 适合用户增强[^1][^2] |

## 选型建议与实施路线图

选型建议遵循“场景驱动与最小权限”原则,并强调可扩展与安全合规的平衡:

- 云优先与跨系统编排:优先选择Graph,利用委托/应用权限满足用户交互与服务间编排,结合Webhook进行近实时同步,并通过Application Access Policy限定邮箱范围,实现最小权限与可控访问[^4][^14][^15]。
- 本地深度集成:在需要委托与模拟的场景,选择EWS,结合Exchange Online/本地策略与共享政策进行边界控制;在高安全域中利用内网可控性与统一审计策略保障合规与可观测性[^5][^19][^18]。
- 用户增强与内嵌体验:选择Office.js加载项,避免COM自动化在“新 Outlook”路径上的不确定性,以Web技术与邮箱要求集实现跨平台、轻量与可控的增强;加载项权限应采用“最小权限”分级[^1][^2][^3]。

实施路线图建议:

1) 应用注册与权限授予(Graph)
- 在Entra ID中注册应用,明确权限类型(委托/应用)与范围,提交管理员同意,必要时配置Application Access Policy限定邮箱集合[^14]。
- 对需Metered计费的端点,关联Azure订阅并建立成本监控与阈值告警[^11]。

2) 网络放行与租户限制协同(Graph/Office.js)
- 与网络团队协作,基于Azure Firewall服务标签与必要端点白名单,确保OAuth/OIDC流程不受TLS检查影响;启用租户限制,控制用户只能访问批准的租户资源[^9][^10]。
- 确保Office.js CDN与外接程序资源可达,验证客户端要求集与清单声明的兼容性[^1][^3]。

3) 订阅创建与生命周期管理(Graph)
- 设计订阅与验证令牌流程,确保端点在时限内响应;为订阅建立周期性刷新与过期告警,结合轮询作为兜底策略,形成“近实时+回退”的稳定同步[^15][^16][^17]。

4) 委托/模拟与共享政策配置(EWS)
- 在Exchange Online/本地分别配置委托与模拟,确保最小权限与审计可追踪;根据Sharing Policies配置跨租户与外部访问的合规边界[^19][^18][^5]。

5) 客户端部署与要求集适配(Office.js)
- 制定加载项清单与权限分级策略,验证不同Outlook客户端的要求集版本与能力;建立加载项商店发布/企业分发的渠道策略与版本治理[^1][^2][^3]。

6) 安全审计与可观测性
- 为Graph、EWS与Office.js分别建立端到端指标、日志与告警;对失败重试、订阅过期、策略变更进行治理,确保合规与SLA达标[^15][^9]。

## 风险、限制与缓解措施

- 订阅过期与事件丢失风险:Graph Webhook的订阅存在生命周期,需建立订阅刷新机制与过期告警;在网络不稳定时结合轮询作为兜底,实现“订阅+轮询”的双重保障[^15]。
- 客户端版本与要求集差异:Office.js 能力随要求集版本与客户端声明而变化,需在清单中设置最低版本并进行API可用性条件检查;对新旧客户端差异进行回归测试[^1][^2]。
- 权限过度授予与合规风险:遵循最小权限原则,采用Application Access Policy限定可访问邮箱范围;共享政策需与安全与合规策略一致配置,避免越权访问[^14][^18]。
- 企业网络策略冲突:租户限制与TLS检查若未按现代认证要求配置,将导致认证失败或绕行风险;需与代理团队统一策略,确保OAuth/OIDC端点放行与TLS检查兼容[^10][^9]。
- COM自动化前景风险:“新 Outlook(Monarch)”对Interop支持的变化导致长期不确定性;应避免将COM作为服务端或大规模客户端策略的核心路径,转向Office.js或Graph/EWS架构[^7][^8][^21]。

## 结论与后续工作

综合来看,Microsoft Graph API以现代认证、细粒度权限与Webhooks驱动的近实时同步能力,适合云优先与混合架构下的企业级日历集成;EWS在委托/模拟与仅本地可控设置方面具有优势,是传统本地深度集成的首选;Office.js加载项为用户增强与内嵌体验提供跨平台与可控的方案,但不适合作为后台批量数据处理路径。在企业IT限制环境下,建议采用“云端Graph + 本地EWS + 客户端Office.js”的组合策略,通过事件驱动与策略治理实现能力与合规的平衡[^4][^5][^1]。

后续建议包括:

- 验证与优化:在沙箱环境中对Graph订阅与端点响应进行压测与稳定性测试;对EWS委托/模拟进行权限边界验证与审计;对Office.js加载项进行要求集与版本适配测试。
- 网络与安全联调:与网络与安全团队联调租户限制与TLS检查策略,确保OAuth/OIDC流程不受阻断;建立审计与告警的统一方案。
- 规模化与成本管理:若采用Graph Data Connect或Metered API,建立计量与成本监控体系;对EWS运维与许可进行周期性评估与容量规划。
- 信息差距与量化补充:补采Graph Webhook的官方限制参数(订阅最大时长、通知频率、重试策略等)的定量数据;提供不同Outlook客户端对Interop与Office.js要求的版本矩阵;整理跨邮箱/共享/委托与扩展属性的边界案例;采集Office.js在企业分发与要求集管理的定量实施数据;以及在GCC等主权云环境下Graph与EWS的具体可用性差异与限制。

通过上述路线与风险缓解,企业可在保障安全与合规的前提下,构建可扩展、可观测且成本可控的日历数据获取与编排能力。

## 信息差距说明

以下信息在当前上下文中未得到官方量化的明确数据,需在实施前进一步验证:

- Graph Webhook(变更通知)的官方限制参数未获得定量数据,包括订阅最大时长、通知频率与重试策略等。
- 不同Outlook客户端版本(经典Outlook、新Outlook/Monarch、Mac/Web)对COM自动化与Office.js支持差异的完整对照矩阵未量化。
- EWS在Exchange Online与本地混合场景的节流策略与性能基线未提供具体数值。
- Graph对跨邮箱/共享/委托与扩展属性(body/attachments/extensions)访问边界的案例型细节未完整收集。
- Office.js加载项在企业大规模分发与要求集管理的定量实施数据未覆盖。
- 在主权云环境(如GCC)下的Graph与EWS可用性差异与具体限制未采集。
- 企业代理实施TLS检查与租户限制协同的具体配置与影响缺少操作型细节。
- 成本估算模型(调用量、对象量、订阅刷新频率)与观测数据的量化案例尚未提供。

## 参考文献

[^1]: Outlook 外接程序 API - Office Add-ins | Microsoft Learn. https://learn.microsoft.com/zh-cn/office/dev/add-ins/outlook/apis  
[^2]: 了解 Office JavaScript API - Office Add-ins | Microsoft Learn. https://learn.microsoft.com/zh-cn/office/dev/add-ins/develop/understanding-the-javascript-api-for-office  
[^3]: Office JavaScript APIs for Office Add-ins - GitHub. https://github.com/OfficeDev/office-js  
[^4]: Working with Calendar Events using the Microsoft Graph API - Practical 365. https://practical365.com/calendar-events-graph-api/  
[^5]: Authentication and EWS in Exchange | Microsoft Learn. https://learn.microsoft.com/en-us/exchange/client-developer/exchange-web-services/authentication-and-ews-in-exchange  
[^6]: 配置 EWS 在 Exchange 中的选项 | Microsoft Learn. https://learn.microsoft.com/zh-cn/exchange/client-developer/exchange-web-services/configuration-options-for-ews-in-exchange  
[^7]: Using Interop.Outlook with the new Outlook - Stack Overflow. https://stackoverflow.com/questions/77339952/using-interop-outlook-with-the-new-outlook  
[^8]: 解决新 Outlook for Windows 中的部署问题 - Microsoft Learn. https://learn.microsoft.com/zh-cn/outlook/troubleshoot/deployment/resolve-deployment-issues  
[^9]: Use Azure Firewall to protect Microsoft 365 | Microsoft Learn. https://learn.microsoft.com/en-us/azure/firewall/protect-office-365  
[^10]: Use tenant restrictions to manage access to SaaS apps - Microsoft Entra. https://learn.microsoft.com/en-us/entra/identity/enterprise-apps/tenant-restrictions  
[^11]: Microsoft Graph 中按流量计费的 API 和服务常见问题解答 | Microsoft Learn. https://learn.microsoft.com/zh-cn/graph/metered-api-faq  
[^12]: Overview of metered APIs and services in Microsoft Graph | Microsoft Learn. https://learn.microsoft.com/en-us/graph/metered-api-overview  
[^13]: 定价 - Microsoft Graph 数据连接 | Microsoft Azure. https://azure.microsoft.com/zh-cn/pricing/details/graph-data-connect/  
[^14]: Microsoft Graph permissions reference | Microsoft Learn. https://learn.microsoft.com/en-us/graph/permissions-reference  
[^15]: 通过 Webhook 接收更改通知 - Microsoft Graph | Microsoft Learn. https://learn.microsoft.com/zh-cn/graph/change-notifications-delivery-webhooks  
[^16]: Receive change notifications through webhooks - Microsoft Graph | Microsoft Learn. https://learn.microsoft.com/en-us/graph/change-notifications-delivery-webhooks  
[^17]: 使用实时源生成交互式 Microsoft Graph 应用 - Microsoft Graph | Microsoft Learn. https://learn.microsoft.com/zh-cn/graph/patterns/interactive-app-with-change-notifications-via-webhooks  
[^18]: Sharing policies in Exchange Online | Microsoft Learn. https://learn.microsoft.com/en-us/exchange/sharing/sharing-policies/sharing-policies  
[^19]: 通过 EWS 以代理身份访问日历 | Microsoft Learn. https://learn.microsoft.com/zh-cn/exchange/client-developer/exchange-web-services/how-to-access-a-calendar-as-a-delegate-by-using-ews-in-exchange  
[^20]: Firewall rules to sync Office 365 calendar to on-prem - Microsoft Q&A. https://learn.microsoft.com/en-us/answers/questions/98724/firewall-rules-to-sync-office-365-calendar-to-on-p  
[^21]: Application interface (Microsoft.Office.Interop.Outlook) | Microsoft Learn. https://learn.microsoft.com/zh-cn/dotnet/api/microsoft.office.interop.outlook.application?view=outlook-pia  
[^22]: Microsoft Exchange Server 许可和常见问题解答 | Microsoft. https://www.microsoft.com/zh-cn/microsoft-365/exchange/microsoft-exchange-server-licensing-licensing-overview  
[^23]: Exchange Server版本 | Microsoft Learn. https://learn.microsoft.com/zh-cn/exchange/plan-and-deploy/deployment-ref/editions-and-versions