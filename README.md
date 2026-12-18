# MMADS 胸片辅助筛查演示

Vue 3 + FastAPI + SQLite。ResNet18 提供整图分类分数，YOLO 标出待复核区域，文本规则提供可追溯的关键词线索。课设演示使用公开或合成样例。系统无法自动确认影像模态，也不提供确诊、临床风险评级或用药决定。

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

## 账号和演示数据

云端模型可在项目根目录 `.env` 中配置（参考 `.env.example`）；后端会自动加载，修改后需重启。已有进程环境变量优先。`.env` 已被 Git 忽略，请勿提交密钥。

- 注册页创建课程演示医生账号，使用用户名登录。只有填写了联系方式的账号才可切换到联系方式登录。
- 后端默认使用 `backend/medical_system.db`。若不想改动已有库，启动前在后端终端设置 `MMADS_DB_PATH` 为另一个绝对路径。
- 如需演示管理员，在后端启动之前设置 `MMADS_ADMIN_USERNAME` 与 `MMADS_ADMIN_PASSWORD`（至少 10 个字符），启动时按需创建。旧库启用过内置管理员的，设置后可更新仍使用旧默认密码的账号，原用户名保留。
- 如需演示关联病历，可设置 `MMADS_DEMO_PATIENT_USERNAME` 和 `MMADS_DEMO_PATIENT_PASSWORD`（至少 8 个字符）。启动时按需创建编号为 `demo-patient` 的示例患者。筛查草稿复核后填写该编号即可关联；若录入了姓名，须与患者账号显示名相符。
- 旧会话在升级后需要重新登录。已有账号使用原密码正常登录后会升级密码哈希。

## 演示流程

1. 登录后进入胸片筛查。输入主诉，或选择胸部 X 光片，点击一键分析。先返回本地证据，点击文本卡可回看命中的原文。新报告保存在本地的缩略预览和文件指纹可用于核对实际输入。
2. 若需要云端复核，在后端进程设置 `SILICONFLOW_API_KEY` 并重启。页面同意后可选择快速摘要（一次请求）或三角色会诊（两个角色并行，最后汇总）。云端任务在后台运行，浏览器通过 FastAPI 的 SSE 接收步骤更新。重新打开历史报告可恢复进度或查看已保存结果。发送的数据包括结构化分数、状态和匹配词。云端超时后仍可继续查看本地证据。
3. 打开报告草稿，核对后导出中文 PDF 或关联病历。有过病历的患者可按姓名或账号检索，首次关联时输入核对过的患者账号编号。历史报告支持按姓名、报告编号、关联状态查询，打开后可继续复核与关联。

## 回归测试

```powershell
# 项目根目录
python -m unittest discover -s backend -p test_diagnosis_reports.py -v

cd frontend
npm run test:unit -- --run
npm run build
```

后端测试使用隔离 SQLite、合成图像及模拟云端响应。
