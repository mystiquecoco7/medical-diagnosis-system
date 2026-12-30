# MMADS 胸片辅助筛查演示

Vue 3 + FastAPI + SQLite。YOLO 提供十类胸片异常定位，ResNet18 提供补充的肺炎整图分类分数，中英文文本分析提取症状、否认、既往及待确认线索和部分测量值。多模态证据对齐按实际异常类别组织定位、主诉和相关核对线索。课设演示使用公开或合成样例。系统无法自动确认影像模态，也不提供确诊、临床风险评级或用药决定。

## 在本机启动

推荐使用已验证的 Python 3.13。Node.js 和前端依赖应在 `frontend` 目录运行。

```powershell
python -m pip install -r requirements.txt
python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

另开一个终端，由项目根目录运行：

```powershell
cd frontend
npm ci
npm run dev
```

访问 `http://localhost:8092`。正式演示可以改用 `npm run build` 后执行 `npm run preview -- --port 8092`。Vite 会将 `/api` 转发到本机 8000 端口。其他部署方式应提供同源 `/api` 代理，或在构建时设置 `VITE_API_BASE_URL`。

首屏加载提示与业务请求共用 API 地址。后端未就绪时也可以点击「先进入登录页」。

## 账号和演示数据

云端模型可在项目根目录 `.env` 中配置（参考 `.env.example`）；后端会自动加载，修改后需重启。已有进程环境变量优先。`.env` 已被 Git 忽略，请勿提交密钥。

- 注册页可选择患者或申请医师账号。首次登录自动进入资料完善页面，患者填写姓名、性别、年龄及选填健康史后进入检查工作台；医师填写姓名、医疗机构、科室、职称和执业证书编号，管理员在管理面板核实资质后开通权限。仅管理员才能执行审核。登录页面使用用户名或账号编号，联系方式用于联系。
- 个人主页的「编辑完整资料」与首次完善资料使用同一个表单；账号名和联系方式等来自注册账号，姓名、健康史或医师执业信息来自相应的角色档案。医师在机器辅诊的患者选择框中点击已有诊疗关系的患者，即可填入姓名、性别、年龄及健康史；从检查工作台打开患者申请时会同时载入该次主诉和上传的胸片。
- 医师可在机器辅诊的「选择患者 / 发起关联」或检查工作台输入患者登录账号或编号发送关联申请，患者在「我的检查」同意后即可选择该档案。负责医师可按需发起辅助会诊。分析完成后可以直接点击「查看本次分析结果」「最近分析结果」或历史报告恢复已保存结果。
- 后端默认使用 `backend/medical_system.db`。若不想改动已有库，启动前在后端终端设置 `MMADS_DB_PATH` 为另一个绝对路径。
- 如需演示管理员，在后端启动之前设置 `MMADS_ADMIN_USERNAME` 与 `MMADS_ADMIN_PASSWORD`（至少 10 个字符），启动时按需创建。旧库启用过内置管理员的，设置后可更新仍使用旧默认密码的账号，原用户名保留。
- 如需演示关联病历，可设置 `MMADS_DEMO_PATIENT_USERNAME` 和 `MMADS_DEMO_PATIENT_PASSWORD`（至少 8 个字符）。启动时创建编号为 `demo-patient` 的示例患者，患者登录后向指定医师提交检查请求即可建立检查关系。
- 旧会话在升级后需要重新登录。已有账号使用原密码正常登录后会升级密码哈希。

## 演示流程

1. 患者进入「我的检查」，保存个人档案，选择医师，提交主诉及可选胸片，确认向负责医师共享本次检查资料。
2. 医师从「检查工作台」打开请求，或选择已有授权的患者创建草稿。上传普通图片或未压缩单帧 CR/DX 胸部 DICOM（上限 12 MiB），也可用摄像头拍摄已有胸片。系统提供尺寸、对比度、模糊和曝光技术提示，医师核对影像类型及患者归属后才可启动影像分析。主诉支持中英文常见症状规则。
3. 在后端进程配置 `SILICONFLOW_API_KEY` 并重启后，负责医师可直接点快速摘要（一次请求）或三角色会诊（两个角色并行，最后拟定建议）。医师提交时发送结构化分数、影像线索及匹配词。云端任务使用数据库、有限并发和 SSE 更新。重新打开历史报告可恢复进度或查看已保存结果。
4. 医师核对筛查证据，确认结论，编写检查说明、诊断方向和后续建议。临时就诊可直接出具患者版 PDF。需要同步到账号时，按姓名搜索可访问的注册患者，核对身份后关联发布。每次修订生成新版本，只有关联患者可从账号看到对应的正式版本。

多台电脑共同使用时，请打开同一个部署地址并登录同一位医生的账号。各电脑单独启动后端时，默认分别读各自的 SQLite 库。开发或预览前端也可在启动前设定 `MMADS_API_PROXY_TARGET`，指向已有的共享后端地址。

## 模型与商业部署准备

- `MMADS_PREPROCESS_PROFILE` 默认 `clahe_gray_v1`，可选择 `rgb_resize_v1`。训练、验证与推理共用配置；`MMADS_MODEL_PATH` 指向 ResNet18 权重，`MMADS_DATA_DIR` 指向数据集。报告记录权重 SHA-256 摘要和预处理配置。现有权重的训练来源和临床性能仍待验证。
- 新版 YOLO 优先加载 `models/chestx10_v1.pt`，包含 Atelectasis、Calcification、Consolidation、Effusion、Emphysema、Fibrosis、Fracture、Mass、Nodule、Pneumothorax。旧模型仅在新版权重缺失时使用，实际模型名称和类别覆盖记录在报告中。
- YOLO 正式筛查阈值保持 0.30，0.15 至 0.30 的低置信候选单独显示；分类分数达到参考线时可查看 Grad-CAM 分类关注图。该图不能作为病变边界或精确定位依据，候选区域也需医师复核。
- `models/regional_fusion_v1.pt` 是项目的九类融合权重。融合复用 ResNet18 的 49 个网格特征，对最多 8 个 YOLO 正式框做 ROI Align，将区域特征及中英文主诉线索送入双向交叉注意力。无主诉线索时由影像支路给分，无可用框时使用整图特征。服务启动时校验权重要求的 ResNet18、YOLO 和预处理配置；可以用 `MMADS_FUSION_MODEL_PATH` 指定匹配权重。
- 融合分数的推理期约束：按类主诉门控（仅临床相关的主诉线索可为对应类别打开文本增量）+ 限幅（有定位框的类别 ±0.08，无框类别 ±0.03），不改权重、无需重训。证据页同时给出三类只读对照：① 双向交叉注意力增益对照——同一前向仅关闭交叉注意力（不改权重）重跑，列出「仅影像 / 无交叉注意力 / 完整融合」与原始净增益，例如演示样例 `test/data/cxr/7_IM-2263-1001.dcm.png` 在「咳嗽、发热、咳黄痰三天，伴气短、呼吸困难」主诉下最大原始净增益 0.328（肺实变）；② 词消融因果对照——删除单个主诉词重跑前向的连续原始分差（Δ = 完整 − 删词）；③ 双向注意力对齐——词 × ROI 的多头平均注意力权重。对照均为推理期只读，不参与最终评分。证据页的「词消融因果对照」默认折叠，与「双向交叉注意力对齐」分开展示，避免把注意力偏向与删词连续 Δ 混作同一量。报告正文（`draft_content`）在影像发现之后附「图文融合溯源（自研九类区域融合）」段：九类融合参考分数 + 逐类溯源（影像框证据卡编号 + 词消融原始净 Δ 最大主因词），并注明门控与限幅口径。
- 复现融合实验可运行 `python scripts/train_regional_fusion.py --data D:\MMADS_Fusion\data`。使用 IU X-Ray 2,826 例的单张索引影像与检查指征，沿用原有研究组划分。固定种子 42、留出 449 例的 macro AUROC 为仅整图 0.6383、整图和 ROI 0.6523、整图和 ROI 加主诉 0.6444。融合分数是演示性输出，保存在医生的证据页。
- 指南核对卡（`backend/care_guidance.py`）按已确认诊断结论首段匹配，共收录四类：成人社区获得性肺炎（NICE NG250，18–150 岁）、慢性阻塞性肺疾病/肺气肿（NICE NG115，16–150 岁，附「影像肺气肿不等同慢阻肺诊断」注）、肺结核（NICE NG33）、疑似肺癌或肺部结节/肿块转诊路径（NICE NG12，允许「疑似/可疑」表述）。含待排/排除/否认等表述、年龄缺失或不符适用区间时不附卡，并提示原因与手动填写；新增 NG115/NG33/NG12 的来源版本标为「现行版」，章节锚点为通用 Recommendations 页，演示前可按需核对官方页面。
- 机器辅诊可勾选本地 MedGemma 1.5 4B 生成胸片描述。默认读取 `test/bin/llama/` 中的 `llama-mtmd-cli` 和 `test/models/` 中的 1.5 4B GGUF 与 `mmproj15-F16.gguf`，可用 `MMADS_MEDGEMMA_DIR` 指定同结构的本地目录。医师发起会诊时自动带入提取后的影像线索（证据 MG1），医生可在会诊结果里核对引用。原片及完整读片草稿留在本机。
- 数据集须按 `train/val/test` 和 `NORMAL/PNEUMONIA` 组织。运行 `train_pneumonia.py` 训练及 `test.py` 评估之前，需准备经过授权且按患者划分的数据；评估脚本输出分类指标、敏感度、特异度、ROC-AUC 和 Brier 分数。临床阈值、外部验证、图像模态自动分类、完整 DICOM 诊断级阅片及 PACS 集成仍待完成。DICOM 读取仅支持单帧未压缩 CR/DX 胸部、MONOCHROME1/2、≤12 MiB 且 ≤1600 万像素，医师勾选「已确认胸部 X 光片」后才可分析；已用合成 2048×2048 未压缩 ExplicitVRLittleEndian CR 胸片（约 8.39 MB，`_eval_run/MMADS_合成测试_CR胸片.dcm`）走通 check-image → 提交 → 分析全链路，报告 `image_type` 记为「胸部 X 光片（DICOM 转换）」，真实临床 `.dcm` 样本仍待补充复核。
- 当前使用本地 SQLite。真实部署前仍需完善数据加密、备份恢复、身份资质核验、审计管理、留存策略、网络安全和临床验证。旧通用聊天、自由文本云端病历分析与自动用药推荐接口已停用，证据复核使用受控工作台。现有 API 密钥可继续配置。

## 回归测试

```powershell
# 项目根目录
python -m unittest discover -s backend -p test_diagnosis_reports.py -v

cd frontend
npm run test:unit -- --run
npm run build
```

后端测试使用隔离 SQLite、合成图像及模拟云端响应。

使用有 `test.json` 标注的 ChestX-Det10 测试集，可进一步运行真实模型和业务闭环测试（替换为实际 `test_data` 路径）：

```powershell
.\.conda\python.exe -B backend\smoke_clinical_workflow.py "D:\path\to\test_data" --limit 12 --cloud deep
```

该脚本在临时数据库中创建测试账号、填写资料、审核医师、提交胸片、发布报告并验证患者 PDF 与访问权限。指定 `--cloud` 时会使用已配置的云端 API；不指定时只验证本地流程。ChestX-Det10 的标注为胸片异常类型，无法直接计算肺炎二分类准确率。

## 胸腔积液主诉修正实验与复评

医生在机器辅诊中提交胸片，新报告的九类评分下方会显示「胸腔积液 · 主诉修正实验」。可对同一张测试片分别录入空主诉、胸痛伴气短、否认胸痛及气短，比较实验影像基线与修正值。重新打开报告时读取当次结果，旧报告不会补算。

- 主流程继续使用 `models/regional_fusion_v1.pt`。实验分支使用 `models/chest_effusion_correction_cv.pt` 内独立冻结的影像基线，只读取训练过的胸腔积液列。分支复用整图网格和 ROI，明确提及胸痛或呼吸困难时执行双向交叉注意力。有对应框时限幅 ±0.08，无对应框时限幅 ±0.03。
- 此权重只做过训练集内分组交叉验证，独立验证未达门槛。它的结果仅供医生比较，不写入云端证据、患者报告或 PDF，权重缺失或不匹配时保留主流程。分数变化不代表诊断准确率提高。
- 医生可在报告中保留或暂缓不同诊断方向，记录补充检查及结果，再发起复评。支持诊断待明确、待补充检查、诊断已明确和未见明确异常四种状态。发布前由医生核对并确认。

## Windows 一键启动与源码协作

评估胸片二分类模型时，运行 `python test.py --data D:/datasets/chest-xray`，数据目录需包含 `test/NORMAL` 和 `test/PNEUMONIA`。微调 YOLO 时，按 `config/chestx_det10.example.yaml` 准备本地数据配置，再运行 `python yolo_train.py --data D:/datasets/chestx_det10.yaml`。按需指定 `--weights`、`--device` 或 `--tune-iterations`。训练结果保存在 `.local-run/yolo-training`，正式权重由你核对后部署。

双击根目录的 `启动MMADS系统.bat`。脚本会检查 Python 和前端依赖，启动后端（8000）和前端（8092），服务就绪后打开浏览器。脚本优先使用已有的依赖。缺 Python 3.13 或 Node.js 时，通过 Windows 包管理器（WinGet）安装，首次下载需要联网，安装程序可能要求确认。

迁移到另一台 Windows x64 电脑时，退出前后端后，直接把整个项目目录复制到目标电脑，再双击根目录的 `启动MMADS系统.bat` 启动即可。本目录为自包含布局：当前 SQLite 数据库在 `backend/medical_system.db`，Python 环境在 `.conda`，模型权重在 `models`，前端依赖在 `frontend/node_modules`，构建产物写入 `frontend/dist`。复制后保留现有账号、病例和报告，登录仍使用已有账号和密码。

项目中的 `.env` 和 `config/email_config.json` 可能保存本机的云端和邮件密钥。给他人复制时按授权提供这些配置，接收方也可填写自己的密钥。数据库可能包含个人信息和病历，请发给有访问权限的接收方。

在当前电脑手动运行 Python 时，使用 `.conda\python.exe`。项目内也支持传统安装方式，可以按本 README 开头的步骤安装依赖。模型、数据库、邮件配置和 MedGemma 路径均从项目内的原有相对路径读取。

后端路由按功能独立维护，`backend/forum_routes.py` 负责论坛和帖子审核，`backend/medical_record_routes.py` 负责病历读写，`backend/clinical_workflow.py` 负责检查与患者关联，`backend/main.py` 保留应用入口与核心诊断等接口。

多人开发建议各自在已有项目目录中使用 Git 分支进行提交与合并。模型权重和静态素材首次获取后，可以通过 Git 增量同步代码。若需通过文件传输更新，运行：

```powershell
.conda\python.exe -B scripts\package_source.py
```

生成的更新包位于项目内的 `.local-run/packages`。更新包供已有完整项目的电脑覆盖源码使用，依赖目标电脑的模型、字体、图片和运行环境。

加上 `--include-experiment` 可生成包含胸腔积液实验权重的 `MMADS-update-with-experiment.zip`。跨机器更新后端时需重启进程。前端按 `package-lock.json` 使用 npm 安装。
