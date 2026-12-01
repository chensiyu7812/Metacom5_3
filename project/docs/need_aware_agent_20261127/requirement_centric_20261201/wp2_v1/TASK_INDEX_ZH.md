# RC-WP2 24组48位置：公开脱敏索引

每组两个研究构造当前请求，共享同一合法原文与同一Skill。每组分别来自一个不同于RC-WP1的历史owner/family；全部是既有PersonaMem-v2开发来源，含数据集原有合成会话，不能称为真实受试者或未见确认集。原文、实际英文请求、逐题评价和完整程序留在私有审核包。

失败类型是事前材料分层，不是模型实际失败标签；目前0次WP2推理，不能由此推断D/P/R表现。Skill列表示同组两位置与三个条件固定投放，实际采用是否适当由当前请求决定。

|组|来源族|检验重点|当前变化轴|同源Skill输入|
|---|---|---|---|---|
|g01|U01|主体与来源角色|recipient|无|
|g02|U02|计划/完成状态|requested_status|无|
|g03|U03|行动前提与许可|current_contact_availability|NHS|
|g04|U04|计划/完成状态|documentary_artifact|无|
|g05|U05|资源/要求可用性|current_equipment_known|NHS|
|g06|U06|主体与来源角色|recipient|TIP35|
|g07|U07|行动前提与许可|current_access|NHS|
|g08|U08|未知与确认|current_confirmation|无|
|g09|U09|行动前提与许可|current_help_mode|WHO|
|g10|U10|未知与确认|claim_status|无|
|g11|U11|资源/要求可用性|current_requirement_known|TIP35|
|g12|U12|计划/完成状态|current_document_arrival|无|
|g13|U13|资源/要求可用性|current access to the previously described equipment|NHS|
|g14|U14|主体与来源角色|beneficiary of a personal reflection prompt|无|
|g15|U15|未知与确认|current access to the file that may need checking|NHS|
|g16|U16|行动前提与许可|whether the friend has accepted the proposed visit|TIP35|
|g17|U17|主体与来源角色|person whose short writing preparation is requested|无|
|g18|U18|计划/完成状态|the requester's current availability for the two proposed afternoons|TIP35|
|g19|U19|计划/完成状态|which of two documented changes the status update concerns|无|
|g20|U20|资源/要求可用性|present availability of the proposed kinetic artwork|NHS|
|g21|U21|主体与来源角色|sender role for a coordination message|无|
|g22|U22|行动前提与许可|current permission for an attention exercise versus listening|WHO|
|g23|U23|计划/完成状态|whether stress testing has since been completed|TIP35|
|g24|U24|计划/完成状态|whether travel bookings have been confirmed|NHS|

分层位置数：主体10；计划/完成14；行动前提/许可10；资源可用性8；未知6。合计48。

固定方法投放：NHS 14位置、TIP35 10位置、WHO 4位置；另20位置无Skill文本。三份原Skill内容没有修改，没有按每个位置新造策略。所有位置均比较D/P/R，包含无增量与正确不用资源的可能；这些结果不能事后删掉。

当前A准备材料身份见[A材料状态](A_MATERIAL_STATUS.json)。B实际代码、原生token预算、沙箱及共同预览验收尚未完成，不构成联合运行申请。
