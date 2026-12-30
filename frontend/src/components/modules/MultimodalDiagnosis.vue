<script>
import { Promotion, Upload, Camera } from "@element-plus/icons-vue";
import 'element-plus/dist/index.css';
import { getUserInfo, getCookie, multimodalDiagnosisSubmitTask, exportReportPDF, getDiagnosisReports, getDiagnosisReportEvidence, associateDiagnosisReport, confirmDiagnosisGuidance, searchKnownPatients, queueDiagnosisReview, followDiagnosisReview, clinicalGet, clinicalPost } from '@/api/api';
import { errHandle, successHandle } from  "@/utils/tools";
import EvidenceWorkbench from './EvidenceWorkbench.vue';
import MultimodalAlignment from './MultimodalAlignment.vue';
import ChestImageCamera from './ChestImageCamera.vue';
import ScreeningPipeline from './ScreeningPipeline.vue';
import PatientReportExplanation from './PatientReportExplanation.vue';

const careUpdateFields = [
    { key: 'check_plan', model: 'checkPlan', label: '检查计划' },
    { key: 'patient_summary', model: 'patientSummary', label: '本次检查说明' },
    { key: 'patient_directions', model: 'diagnosticDirections', label: '诊断方向与待确认事项' },
    { key: 'patient_next_steps', model: 'doctorAdvice', label: '接下来怎么办' },
];
const diagnosticStatuses = {
    pending: '诊断待明确', awaiting_checks: '待补充检查',
    confirmed: '诊断已明确', no_abnormality: '未见明确异常',
};
const newEntryId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),
    byte => byte.toString(16).padStart(2, '0')).join('');

export default
{
    name:'MultimodalDiagnosis',
    props: {
        embeddedReportId: { type: String, default: '' },
        startWithReportDetail: Boolean,
    },
    emits: ['report-updated', 'report-dismissed'],
    components:
    {
      EvidenceWorkbench,
      MultimodalAlignment,
      ChestImageCamera,
      ScreeningPipeline,
      PatientReportExplanation,
      "Promotion":Promotion,
      Upload,
      Camera
    },
    data()
    {
      return{
        md_userId:'',
        md_userRole: '',
        md_input:'',
        md_resultFormVisible:false,
        md_img_base64String:'',
        imageName: '',
        imageReadId: 0,
        cameraVisible: false,
        imageQuality: null,
        imageQualityError: '',
        imagePreview: '',
        chestConfirmed: false,
        localMedGemma: false,
        requestId: '',
        requestProcessed: false,
        intakeReportId: '',
        recentReport: null,
        selectedPatientId: '',
        patientLookup: '',
        patientHistory: '',
        patientPickerVisible: false,
        pickerPurpose: 'intake',
        pickerQuery: '',
        pickerPatients: [],
        pickerChoice: null,
        pickerLoading: false,
        pickerSequence: 0,
        patientSuggestionSequence: 0,
        pickerError: '',
        inviteAccount: '',
        inviteMessage: '',
        inviteSending: false,
        md_text_language:'zh',
        text_table: [],  
        md_analyzing: false,
        screeningExecution: null,
        screeningController: null,
        md_fullReportVisible: false,

        md_patient_name: '',
        md_patient_sex: '',
        md_patient_age: '',
        imageReading: false,
        submittedImage: '',
        evidence: [],
        evidenceWarning: '',
        localElapsed: 0,
        cloudAvailable: false,
        cloudConfigured: null,
        cloudAuthorized: null,
        reviewResult: null,
        reviewMode: '',
        savedReviews: {},
        pendingMode: '',
        reviewStage: '',
        reviewReconnectMode: '',
        reviewController: null,
        evidenceReport: null,
        reportHistoryVisible: false,
        reportHistory: [],
        reportHistoryLoading: false,
        reportHistoryQuery: '',
        reportHistoryState: 'all',
        reportHistoryPage: 1,
        reportHistoryTotal: 0,
        openingReportId: '',
        linkPatientId: '',
        linkPatientName: '',
        linkConfirmed: false,
        linkSaving: false,
        doctorConclusion: '',
        doctorAdvice: '',
        patientSummary: '',
        diagnosticDirections: '',
        careDraft: null,
        careFollowup: '',
        diagnosticStatus: 'pending',
        diagnosticStatuses,
        standardCondition: '',
        selectedDirections: [],
        followupChecks: [],
        requestOriginalImage: '',
        imageUseNote: '',
        originalSubmission: null,
        originalSubmissionLoading: false,
        checkPlan: '',
        diagnosticRounds: [],
        roundSaving: false,
        careUpdate: null,
        careUpdateRequest: null,
        guidelineSourceIds: [],
        careLoading: false,
        publication: null,
        linkedRecord: null,
        canAssociate: false,
        
        // 医生信息（从登录用户获取）
        md_doctor_name: '',
        md_doctor_hospital: '',
        md_doctor_department: '',
        md_doctor_phone: '',
        
        // 热力图
        // 完整报告弹窗
        md_reportData: {
            report_id: '',
            patient_name: '',
            patient_sex: '',
            patient_age: '',
            doctor_name: '',
            doctor_hospital: '',
            doctor_department: '',
            doctor_phone: '',
            created_at: '',
            image_type: '',
            resnet_score: '',
            lesion_location: '',
            image_findings: '',
            symptoms_text: '',
            extracted_symptoms: '',
            initial_diagnosis: '',
            final_diagnosis: '',
            severity: '',
            severity_display: '',
            reasoning: '',
            advice_list: [],
            heatmap_image: ''
        }
        
      }
    },
    computed: {
      isTemporaryPublication() {
        return !!this.publication && !this.publication.patient_id;
      },
      carePhase() {
        if (this.careDraft) return this.linkConfirmed ? 3 : 2;
        if (this.publication && this.doctorConclusion.trim() === this.publication.conclusion
            && this.doctorAdvice.trim() === this.publication.advice
            && this.patientSummary.trim() === (this.publication.patient_explanation?.summary || '')
            && this.diagnosticDirections.trim() === (this.publication.patient_explanation?.directions || '')) return 4;
        return 1;
      },
      reportReviewDraft() {
        const isPlan = role => ['诊疗建议拟定', '汇总角色'].includes(role.role) && ['completed', 'partial'].includes(role.status);
        return (this.reviewMode === 'deep' ? this.reviewResult?.results?.find(isPlan) : null) ||
          this.savedReviews.deep?.results?.find(isPlan);
      },
      diagnosticIntent() {
        if (['confirmed', 'no_abnormality'].includes(this.diagnosticStatus)) return 'report';
        return this.careFollowup.trim() || this.followupChecks.some(check => check.status === 'completed' && check.result.trim()) ? 'reassess' : 'plan';
      },
      directionOptions() {
        if (this.diagnosticIntent === 'report') return [];
        return (this.reportReviewDraft?.differential || []).filter(option =>
          !this.selectedDirections.some(item => item.title.trim() === option.title.trim()));
      },
      careStepHint() {
        if (this.diagnosticStatus === 'no_abnormality') return '说明本次检查范围和仍需关注的症状，由医生决定是否随访。';
        if (this.diagnosticStatus === 'confirmed') return '根据本次结论、历次检查和医师意见更新患者说明与后续安排。';
        if (this.diagnosticIntent === 'reassess') return '对照新增结果与前次判断，逐项复评。只有医生可以修改诊断状态。';
        return '从会诊方向中选出需要核对的项目。拿到检查结果后，在这里录入并复评。';
      },
      incompleteProgress() {
        if (this.selectedDirections.some(d => !d.title.trim() && (d.note?.trim() || d.decision !== 'undecided'))) return '请补充诊断方向名称';
        if (this.followupChecks.some(c => !c.title.trim() && (c.result.trim() || c.purpose?.trim() ||
          c.planned_at || c.observed_at || c.source?.trim() || c.status !== 'planned'))) return '请填写对应的检查项目名称';
        return '';
      },
      diagnosticActionLabel() {
        if (this.diagnosticStatus === 'no_abnormality') return '生成检查说明与随访建议';
        return {plan: '生成检查计划', reassess: '综合复评', report: '生成确诊后建议'}[this.diagnosticIntent];
      },
      progressBusy() {
        return this.roundSaving || !!this.careUpdateRequest || this.linkSaving || this.careLoading;
      },
      canImportPatientDraft() {
        if (this.diagnosticIntent !== 'plan' || this.publication) return false;
        const draft = this.reportReviewDraft;
        return !!draft && ((!this.patientSummary.trim() && !!draft.patient_summary) ||
          (!this.diagnosticDirections.trim() && !!draft.patient_directions) ||
          (!this.doctorAdvice.trim() && !!draft.patient_next_steps));
      },
      careUpdateChanges() {
        return careUpdateFields.flatMap(field => {
          const value = this.careUpdate?.[field.key];
          if (!value || this[field.model].trim() === value) return [];
          return [{...field, current: this[field.model], value}];
        });
      },
    },
    methods: {
    md_pageLoad() {
        this.md_userId = getCookie('userId');
        
        getUserInfo(this.md_userId).then((res) => {
            const info = res.data?.userInfo;
            if (!info || res.data.code !== 0) return;
            // role is the server's permission field; userType is the editable profile type.
            this.md_userRole = info.role || '';
            this.md_doctor_name = info.displayName || info.userName || '';
            this.md_doctor_hospital = info.clinicalProfile?.hospital || info.userFrom || '';
            this.md_doctor_phone = info.userContact || '';
            this.md_doctor_department = info.department || '';
            if (this.md_userRole === 'doctor') this.loadRecentReport();
        }).catch(() => {
            this.md_userRole = '';
        });
    },
    
    deleteRow(index) {
        this.text_table.splice(index, 1);
    },
    
    addRow() {
        const text = this.md_input.trim();
        if (!text) return;
        this.text_table.push({text});
        this.md_input = '';
    },
    
    openFilePicker() {
        this.$refs.md_imgShow?.click();
    },

    handleFileChange() {
        const picker = this.$refs.md_imgShow;
        const file = picker.files?.[0];
        picker.value = '';
        if (file) this.readSelectedImage(file);
    },

    useCameraImage(file) {
        this.cameraVisible = false;
        this.readSelectedImage(file);
    },

    readSelectedImage(file) {
        if (file.size > 12 * 1024 * 1024) {
            this.$message.warning('图片不能超过 12 MiB');
            return;
        }
        const readId = ++this.imageReadId;
        const reader = new FileReader();
        this.imageReading = true;
        reader.onload = async () => {
            if (readId !== this.imageReadId) return;
            this.md_img_base64String = reader.result;
            this.imageName = file.name;
            this.chestConfirmed = false;
            await this.checkSelectedImage(readId);
        };
        reader.onerror = () => {
            if (readId !== this.imageReadId) return;
            this.imageReading = false;
            this.$message.error('图片读取失败，请重新选择');
        };
        reader.readAsDataURL(file);
    },

    clearSelectedImage() {
        ++this.imageReadId;
        this.imageReading = false;
        this.imageName = '';
        this.md_img_base64String = '';
        this.imageQuality = null;
        this.imagePreview = '';
        this.imageQualityError = '';
        this.chestConfirmed = false;
    },

    async checkSelectedImage(readId) {
        this.imageReading = true;
        this.imageQuality = null;
        this.imageQualityError = '';
        this.imagePreview = '';
        try {
            const {data} = await clinicalPost('check-image', {imageBase64: this.md_img_base64String});
            if (readId !== this.imageReadId) return;
            this.imageQuality = data.data;
            this.imagePreview = data.data.preview || '';
        } catch (error) {
            if (readId !== this.imageReadId) return;
            this.imageQualityError = error.response?.data?.detail || '无法完成影像质量检查，请重试';
        } finally {
            if (readId === this.imageReadId) this.imageReading = false;
        }
    },

    async loadRecentReport() {
        try {
            const {data} = await getDiagnosisReports({page:1,limit:1,query:'',state:'all'});
            if (!this.intakeReportId) this.recentReport = data.data?.[0] || null;
        } catch { /* Historical results remain accessible through report history. */ }
    },

    openSavedReport(reportId) {
        if (!reportId) return;
        if (this.evidenceReport?.report_id === reportId) {
            this.md_fullReportVisible = false;
            this.md_resultFormVisible = true;
        } else this.openHistoricalEvidence(reportId);
    },

    async openPatientPicker(purpose = 'intake', query = '') {
        ++this.pickerSequence;
        this.pickerPurpose = purpose;
        this.pickerQuery = query;
        this.pickerPatients = [];
        this.pickerChoice = null;
        this.pickerLoading = false;
        this.pickerError = '';
        this.inviteMessage = '';
        this.inviteAccount = '';
        this.patientPickerVisible = true;
        if (query.trim()) await this.loadPickerPatients();
    },

    async suggestPatients(query, callback) {
        const sequence = ++this.patientSuggestionSequence;
        if (!query.trim() || this.md_userRole !== 'doctor' || this.selectedPatientId || this.requestId || this.md_analyzing) {
            callback([]);
            return;
        }
        try {
            const {data} = await searchKnownPatients(query.trim());
            if (sequence === this.patientSuggestionSequence) {
                const linked = (data.data || []).map(patient => ({...patient, value: patient.full_name || patient.patient_name}));
                const historical = (data.historical || []).map(record => ({
                    ...record, value: record.patient_name, historical: true
                }));
                callback([...linked, ...historical]);
            }
        } catch {
            if (sequence === this.patientSuggestionSequence) callback([]);
        }
    },

    async loadPickerPatients() {
        const sequence = ++this.pickerSequence;
        this.pickerChoice = null;
        this.pickerPatients = [];
        this.pickerError = '';
        if (!this.pickerQuery.trim()) {
            this.pickerLoading = false;
            return;
        }
        this.pickerLoading = true;
        try {
            const {data} = await searchKnownPatients(this.pickerQuery.trim());
            if (sequence === this.pickerSequence) this.pickerPatients = data.data || [];
        } catch (err) {
            if (sequence === this.pickerSequence) {
                this.pickerPatients = [];
                this.pickerError = err.response?.data?.detail || '无法加载患者列表';
            }
        } finally {
            if (sequence === this.pickerSequence) this.pickerLoading = false;
        }
    },

    async selectNameSuggestion(patient) {
        if (patient.historical) this.selectPatient(patient);
        else await this.openPatientPicker('intake', patient.value);
    },

    choosePickerPatient(patient) {
        if (this.pickerPurpose === 'publish') {
            const current = this.md_reportData;
            const age = value => String(value || '').trim().replace(/\s*(?:周)?岁$/, '');
            const usable = value => value && !['未提供', '待填写', '未知'].includes(value);
            const mismatches = [
                ['姓名', current.patient_name, patient.full_name || patient.patient_name],
                ['性别', current.patient_sex, patient.sex],
                ['年龄', age(current.patient_age), age(patient.age)],
            ].filter(([, first, second]) => usable(first) && usable(second) && first !== second);
            if (mismatches.length) {
                this.pickerError = '检查资料与患者档案不一致 · ' + mismatches.map(([label]) => label).join('、');
                return;
            }
            this.linkPatientId = patient.patient_id;
            this.linkPatientName = patient.full_name || patient.patient_name;
            this.linkConfirmed = false;
        } else this.selectPatient(patient);
        this.patientPickerVisible = false;
    },

    async sendPatientInvite() {
        if (!this.inviteAccount.trim() || this.inviteSending) return;
        this.inviteSending = true;
        this.pickerError = '';
        try {
            const {data} = await clinicalPost('patient-links',{account:this.inviteAccount.trim()});
            this.inviteMessage = data.state === 'approved' ? '该患者已关联，请刷新列表选择。' : data.state === 'revocation_pending' ? '该患者正在等待管理员批准解除关联。' : '申请已发送。请患者登录「我的检查」，点击同意关联，然后刷新列表。';
            await this.loadPickerPatients();
        } catch (err) { this.pickerError = err.response?.data?.detail || '发送关联申请失败'; }
        finally { this.inviteSending = false; }
    },

    selectPatient(patient) {
        ++this.patientSuggestionSequence;
        if (patient.historical) {
            this.selectedPatientId = '';
            this.patientLookup = '';
            this.md_patient_name = patient.patient_name;
            this.md_patient_sex = ['男', '女'].includes(patient.sex) ? patient.sex : '';
            this.md_patient_age = patient.age || '';
            this.patientHistory = '';
            this.chestConfirmed = false;
            this.$message.info('已填入历史检查姓名和基本资料，请核对患者信息。');
            return;
        }
        this.selectedPatientId = patient.patient_id;
        this.patientLookup = patient.patient_name || patient.full_name;
        this.md_patient_name = patient.full_name || patient.patient_name;
        this.md_patient_sex = patient.sex || '';
        this.md_patient_age = patient.age || '';
        this.patientHistory = patient.history || '';
        this.chestConfirmed = false;
    },

    resetIntake() {
        this.requestId = '';
        this.requestProcessed = false;
        this.requestOriginalImage = '';
        this.imageUseNote = '';
        this.intakeReportId = '';
        this.selectedPatientId = '';
        this.md_patient_name = '';
        this.md_patient_sex = '';
        this.md_patient_age = '';
        this.patientHistory = '';
        this.patientLookup = '';
        this.md_input = '';
        this.text_table = [];
        this.clearSelectedImage();
    },

    async loadClinicalRequest(id) {
        try {
            const {data} = await clinicalGet('requests/' + encodeURIComponent(id));
            const entry = data.data;
            this.resetIntake();
            this.requestId = entry.request_id;
            this.requestProcessed = false;
            this.selectPatient(entry.patient);
            this.text_table = entry.complaint ? [{text: entry.complaint}] : [];
            this.md_img_base64String = entry.imageBase64 || '';
            this.requestOriginalImage = this.md_img_base64String;
            this.chestConfirmed = false;
            if (this.md_img_base64String) {
                this.imageName = '患者提交的影像';
                await this.checkSelectedImage(++this.imageReadId);
            }
        } catch (error) {
            this.$message.error(error.response?.data?.detail || '无法加载检查请求');
        }
    },
    
    getResult() {
        if (this.intakeReportId) { this.openSavedReport(this.intakeReportId); return; }
        if (this.md_analyzing || this.imageReading || this.pendingMode || this.requestProcessed) return;
        if (this.md_userRole !== 'doctor') {
            this.$message.warning('胸片筛查由已审核医师完成');
            return;
        }
        this.addRow();
        if (this.text_table.length === 0 && !this.md_img_base64String) {
            this.$message.warning('请填写主诉或上传胸片');
            return;
        }
        if (this.md_img_base64String && (!this.chestConfirmed || !this.imageQuality || this.imageQualityError)) {
            this.$message.warning('请先完成影像检查并确认当前胸片');
            return;
        }
        
        this.md_analyzing = true;
        var text_arr = this.text_table.map(item => item.text);
        
        const requestData = {
            language: this.md_text_language,
            texts: text_arr,
            imageBase64: this.md_img_base64String,
            patient_name: this.md_patient_name || '未提供',
            patient_sex: this.md_patient_sex || '未提供',
            patient_age: this.md_patient_age || '未提供',
            patient_history: this.patientHistory,
            patientId: this.selectedPatientId,
            requestId: this.requestId,
            confirmedChestXray: this.chestConfirmed,
            localMedGemma: Boolean(this.md_img_base64String && this.localMedGemma),
            imageUseNote: this.imageUseNote.trim(),
        };
        
        this.screeningExecution = {
            prepare: 'queued',
            yolo: requestData.imageBase64 ? 'queued' : 'skipped',
            resnet: requestData.imageBase64 ? 'queued' : 'skipped',
            text: text_arr.length ? 'queued' : 'skipped',
            fusion: requestData.imageBase64 ? 'queued' : 'skipped',
            score: requestData.imageBase64 ? 'queued' : 'skipped',
            medgemma: requestData.localMedGemma ? 'queued' : 'skipped',
            evidence: 'queued',
            save: 'queued',
        };
        const controller = new AbortController();
        this.screeningController = controller;
        this.$nextTick(() => {
            this.$refs.localScreeningProgress?.scrollIntoView?.({ block: 'nearest' });
        });
        let openReport = false;
        const showStage = ({stage, status}) => {
            if (controller.signal.aborted || this.screeningController !== controller || !Object.hasOwn(this.screeningExecution, stage)) return;
            if (status === 'running') {
                for (const key of Object.keys(this.screeningExecution)) {
                    if (this.screeningExecution[key] === 'running') this.screeningExecution[key] = 'done';
                }
            }
            this.screeningExecution[stage] = status;
        };
        multimodalDiagnosisSubmitTask(requestData, showStage, controller.signal).then((res) => {
            if (controller.signal.aborted) return;
            if (res.data.code != 0) {
                errHandle("诊断失败：" + res.data.msg);
                return;
            }
            
            const data = res.data.data;
            
            this.submittedImage = data.report_data?.image_preview || requestData.imageBase64;
            this.evidence = data.evidence || [];
            this.evidenceWarning = data.evidence_warning || '';
            this.localElapsed = data.elapsed_ms || 0;
            this.cloudAvailable = data.cloud_available === true;
            this.cloudConfigured = data.cloud_configured ?? null;
            this.cloudAuthorized = data.cloud_authorized ?? null;
            this.stopReviewStream();
            this.reviewResult = null;
            this.reviewMode = '';
            this.savedReviews = {};
            
            // 保存完整报告数据
            if (data.report_data) {
                this.md_reportData = data.report_data;
                this.originalSubmission = null;
                this.evidenceReport = data.report_data;
                this.linkPatientId = data.assigned_patient_id || '';
                this.linkPatientName = data.assigned_patient_id ? data.report_data.patient_name : '';
                this.linkConfirmed = false;
                this.doctorConclusion = '';
                this.doctorAdvice = '';
                this.patientSummary = '';
                this.diagnosticDirections = '';
                this.careDraft = null;
                this.resetCareUpdate();
                this.publication = null;
                this.restoreDiagnosticProgress([]);
                this.guidelineSourceIds = [];
                this.linkedRecord = null;
                this.canAssociate = true;
                this.requestProcessed = true;
                this.intakeReportId = data.report_data.report_id;
                this.recentReport = {report_id: data.report_data.report_id, patient_name:data.report_data.patient_name, created_at:data.report_data.created_at};
                openReport = true;
            }
        }).catch((err) => {
            if (!controller.signal.aborted) errHandle("请求失败：" + err.message);
        }).finally(() => {
            if (this.screeningController === controller) {
                this.screeningController = null;
                this.screeningExecution = null;
                this.md_analyzing = false;
                if (openReport) this.md_resultFormVisible = true;
            }
        });
    },  

    viewFullReport() {
        this.md_resultFormVisible = false;
        this.md_fullReportVisible = true;
    },
    
    async exportPDF(reportId = this.md_reportData.report_id, audience) {
        if (!reportId) {
            this.$message.warning('没有可导出的报告');
            return;
        }
        
        try {
            await exportReportPDF(reportId, audience ? this.publication?.version : undefined, audience);
            this.$message.success('PDF导出成功');
        } catch (error) {
            this.$message.error('PDF导出失败');
        }
    },
    async requestEvidenceReview(mode) {
        if (this.pendingMode || this.reviewReconnectMode || !this.cloudAvailable || !this.evidenceReport?.report_id) return;
        const reportId = this.evidenceReport.report_id;
        this.pendingMode = mode;
        this.reviewMode = mode;
        this.reviewResult = null;
        this.reviewStage = 'queue';
        this.reviewReconnectMode = '';
        try {
            const {data} = await queueDiagnosisReview(reportId, mode);
            if (this.evidenceReport.report_id !== reportId) return;
            this.applyReviewState(mode, data.data);
            if (data.data.status === 'running') this.watchReview(reportId, mode);
        } catch (err) {
            if (this.evidenceReport?.report_id !== reportId) return;
            this.pendingMode = '';
            this.reviewResult = {status: 'unavailable', results: []};
            this.$message.error(err.response?.data?.detail || '云端暂不可用，已保留本地证据');
        }
    },
    applyReviewState(mode, state) {
        const running = state.status === 'running';
        this.pendingMode = running ? mode : '';
        this.reviewStage = state.stage || '';
        this.reviewMode = mode;
        if (!running) {
            this.reviewReconnectMode = '';
            this.reviewResult = state.result || {status: state.status, results: []};
            if (state.status === 'completed') this.savedReviews[mode] = this.reviewResult;
        }
    },
    async watchReview(reportId, mode) {
        this.reviewController?.abort();
        const controller = new AbortController();
        this.reviewController = controller;
        this.pendingMode = mode;
        this.reviewReconnectMode = '';
        try {
            await followDiagnosisReview(reportId, mode, controller.signal, state => {
                if (!controller.signal.aborted && this.reviewController === controller && this.evidenceReport?.report_id === reportId) this.applyReviewState(mode, state);
            });
            if (!controller.signal.aborted && this.reviewController === controller && this.pendingMode === mode) {
                this.pendingMode = '';
                this.reviewReconnectMode = mode;
            }
        } catch {
            if (!controller.signal.aborted) {
                this.pendingMode = '';
                this.reviewReconnectMode = mode;
            }
        } finally {
            if (this.reviewController === controller) this.reviewController = null;
        }
    },
    stopReviewStream() {
        this.reviewController?.abort();
        this.reviewController = null;
        this.pendingMode = '';
        this.reviewStage = '';
        this.reviewReconnectMode = '';
    },
    async openReportHistory() {
        this.reportHistoryVisible = true;
        await this.loadReportHistory(this.reportHistoryPage);
    },
    async loadReportHistory(page = 1) {
        if (this.reportHistoryLoading) return;
        this.reportHistoryLoading = true;
        try {
            const {data} = await getDiagnosisReports({
                page, limit: 10, query: this.reportHistoryQuery.trim(), state: this.reportHistoryState,
            });
            this.reportHistory = data.data || [];
            this.reportHistoryTotal = data.total || 0;
            this.reportHistoryPage = page;
        } catch {
            this.reportHistory = [];
            this.reportHistoryTotal = 0;
            this.$message.error('无法加载报告历史');
        } finally {
            this.reportHistoryLoading = false;
        }
    },
    async openHistoricalEvidence(reportId) {
        if (this.openingReportId || this.linkSaving) return;
        this.openingReportId = reportId;
        try {
            const {data} = await getDiagnosisReportEvidence(reportId);
            const snapshot = data.data;
            this.stopReviewStream();
            this.evidenceReport = snapshot.report_data;
            this.md_reportData = snapshot.report_data;
            this.originalSubmission = null;
            this.publication = snapshot.publication || null;
            this.linkPatientId = snapshot.publication?.patient_id || snapshot.assigned_patient_id || '';
            this.linkPatientName = this.linkPatientId ? snapshot.report_data.patient_name : '';
            this.linkConfirmed = false;
            this.careDraft = snapshot.care_draft || null;
            this.resetCareUpdate();
            this.guidelineSourceIds = [];
            this.doctorConclusion = this.careDraft?.conclusion || snapshot.publication?.conclusion || '';
            this.doctorAdvice = this.careDraft && this.careDraft.conclusion !== snapshot.publication?.conclusion
                ? '' : snapshot.publication?.advice || '';
            this.patientSummary = snapshot.publication?.patient_explanation?.summary || '';
            this.diagnosticDirections = snapshot.publication?.patient_explanation?.directions || '';
            this.restoreDiagnosticProgress(snapshot.diagnostic_rounds || []);
            this.linkedRecord = snapshot.linked_record;
            this.canAssociate = snapshot.can_associate;
            this.submittedImage = snapshot.report_data.image_preview || '';
            this.evidence = snapshot.evidence;
            this.evidenceWarning = snapshot.evidence_warning;
            this.localElapsed = snapshot.elapsed_ms;
            this.cloudAvailable = snapshot.cloud_available;
            this.cloudConfigured = snapshot.cloud_configured ?? null;
            this.cloudAuthorized = snapshot.cloud_authorized ?? null;
            this.savedReviews = snapshot.reviews;
            const deepReview = snapshot.reviews.deep || snapshot.review_jobs?.deep?.result;
            this.reviewResult = deepReview || snapshot.review;
            this.reviewMode = deepReview ? 'deep' : snapshot.reviews.quick ? 'quick' : '';
            this.reportHistoryVisible = false;
            if (this.startWithReportDetail) this.viewFullReport();
            else this.md_resultFormVisible = true;
            const jobs = Object.entries(snapshot.review_jobs || {});
            const active = jobs.find(([, job]) => job.status === 'running');
            if (active) {
                const [mode, state] = active;
                this.applyReviewState(mode, state);
                this.watchReview(reportId, mode);
            } else if (!this.reviewResult && jobs.length) {
                this.applyReviewState(...jobs[0]);
            }
        } catch (err) {
            this.$message.warning(err.response?.data?.detail || '无法打开历史报告');
        } finally {
            this.openingReportId = '';
            this.dismissEmbeddedReport();
        }
    },
    dismissEmbeddedReport() {
        if (this.embeddedReportId && !this.md_resultFormVisible && !this.md_fullReportVisible) {
            this.$emit('report-dismissed');
        }
    },
    viewSavedReview(mode) {
        if (this.pendingMode || !this.savedReviews[mode]) return;
        this.reviewMode = mode;
        this.reviewResult = this.savedReviews[mode];
    },
    invalidateCareDraft() {
        for (const source of this.careDraft?.sources || []) {
            if (this.guidelineSourceIds.includes(source.id)) this.removeGuideline(source);
        }
        this.careDraft = null;
        this.linkConfirmed = false;
    },
    async saveCareDiagnosis() {
        const conclusion = this.doctorConclusion.trim();
        const reportId = this.md_reportData.report_id;
        if (!conclusion || !reportId || this.careLoading || this.linkSaving) return;
        this.careLoading = true;
        try {
            const {data} = await confirmDiagnosisGuidance(reportId, conclusion, this.publication?.version || 0, {
                expectedRevision: this.diagnosticRounds[0]?.revision || 0,
                diagnosticStatus: this.diagnosticStatus, standardCondition: this.standardCondition,
            });
            if (data.code !== 0) throw new Error(data.msg);
            if (reportId !== this.md_reportData.report_id || conclusion !== this.doctorConclusion.trim()) return;
            this.invalidateCareDraft();
            this.careDraft = data.data;
        } catch (err) {
            this.$message.error(err.response?.data?.detail || err.message || '无法保存诊断');
        } finally {
            this.careLoading = false;
        }
    },
    addGuideline(source) {
        if (this.guidelineSourceIds.includes(source.id)) return;
        const paragraphs = this.doctorAdvice.trim() ? this.doctorAdvice.trim().split('\n\n') : [];
        if (!paragraphs.includes(source.draft)) paragraphs.push(source.draft);
        const advice = paragraphs.join('\n\n');
        if (advice.length > 4000) {
            this.$message.warning('医师建议最多4000字，请先精简内容');
            return;
        }
        this.doctorAdvice = advice;
        this.guidelineSourceIds.push(source.id);
        this.linkConfirmed = false;
    },
    removeGuideline(source) {
        this.guidelineSourceIds = this.guidelineSourceIds.filter(id => id !== source.id);
        this.doctorAdvice = this.doctorAdvice.split('\n\n').filter(text => text.trim() !== source.draft).join('\n\n');
        this.linkConfirmed = false;
    },
    importReviewDraft() {
        if (!this.canImportPatientDraft) return;
        const draft = this.reportReviewDraft;
        if (!this.patientSummary.trim()) this.patientSummary = draft.patient_summary || '';
        if (!this.diagnosticDirections.trim()) this.diagnosticDirections = draft.patient_directions || '';
        if (!this.doctorAdvice.trim()) this.doctorAdvice = draft.patient_next_steps || '';
        this.linkConfirmed = false;
    },
    restoreDiagnosticProgress(rounds) {
        this.diagnosticRounds = rounds;
        const latest = rounds[0];
        const publicationStatus = this.publication?.patient_explanation?.status;
        this.diagnosticStatus = this.careDraft?.status || latest?.status || publicationStatus || 'pending';
        this.standardCondition = this.careDraft?.standard_condition || latest?.standard_condition || '';
        this.checkPlan = latest?.check_plan || '';
        this.selectedDirections = latest?.directions.map(item => ({...item})) || [];
        this.followupChecks = latest?.checks?.map(item => ({...item})) || [];
        if (latest && latest.report_version === (this.publication?.version || 0)) {
            this.careFollowup = latest.followup;
            this.careUpdate = latest.draft ? {...latest.draft} : null;
            if (!this.careDraft) this.doctorConclusion = latest.conclusion;
            this.patientSummary = latest.patient_text.summary || '';
            this.diagnosticDirections = latest.patient_text.directions || '';
            this.doctorAdvice = latest.patient_text.advice || '';
        }
    },
    changeDiagnosticStatus() {
        if (this.diagnosticStatus === 'no_abnormality') this.standardCondition = '';
        this.invalidateCareDraft();
        this.changeDiagnosticProgress();
    },
    changeDiagnosticProgress() {
        this.careUpdate = null;
        this.linkConfirmed = false;
    },
    addDiagnosticDirection(suggestion) {
        if (this.selectedDirections.length >= 12) return;
        const {title = '', basis = '', verification = ''} = suggestion || {};
        if (title && this.selectedDirections.some(item => item.title.trim() === title)) return;
        this.selectedDirections.push({id: newEntryId(), title, basis, verification,
            evidence_ids: suggestion?.evidence_ids || [], decision: 'undecided', note: ''});
        this.changeDiagnosticProgress();
    },
    addFollowupCheck() {
        if (this.followupChecks.length >= 12) return;
        this.followupChecks.push({id: newEntryId(), title: '', purpose: '', planned_at: '',
            status: 'planned', result: '', observed_at: '', source: ''});
        this.changeDiagnosticProgress();
    },
    getProgressPayload() {
        return {
            revision: this.diagnosticRounds[0]?.revision || 0,
            status: this.diagnosticStatus,
            standard_condition: this.standardCondition,
            directions: this.selectedDirections.filter(item => item.title.trim()).map(item => ({...item, title: item.title.trim()})),
            checks: this.followupChecks.filter(item => item.title.trim()).map(item => ({...item, title: item.title.trim()})),
            check_plan: this.checkPlan.trim(),
            intent: this.diagnosticIntent,
        };
    },
    getRoundPayload() {
        return {
            reportId: this.md_reportData.report_id,
            expectedVersion: this.publication?.version || 0,
            conclusion: this.doctorConclusion.trim(),
            followup: this.careFollowup.trim(),
            patientSummary: this.patientSummary.trim(),
            diagnosticDirections: this.diagnosticDirections.trim(),
            advice: this.doctorAdvice.trim(),
            standardCondition: this.standardCondition,
            progress: this.getProgressPayload(),
        };
    },
    async saveDiagnosticRound() {
        if (this.incompleteProgress) return this.$message.warning(this.incompleteProgress);
        const payload = this.getRoundPayload();
        if (!payload.reportId || !payload.conclusion || this.progressBusy) return;
        this.roundSaving = true;
        try {
            const {data} = await clinicalPost('diagnostic-round', payload);
            if (this.md_reportData.report_id !== payload.reportId) return;
            this.diagnosticRounds.unshift(data.data);
            this.$message.success('本轮诊断记录已保存');
        } catch (err) {
            this.$message.error(err.response?.data?.detail || '暂时无法保存诊断记录');
        } finally {
            this.roundSaving = false;
        }
    },
    resetCareUpdate() {
        this.careFollowup = '';
        this.careUpdate = null;
        this.careUpdateRequest = null;
    },
    async requestCareUpdate() {
        if (this.incompleteProgress) return this.$message.warning(this.incompleteProgress);
        if (this.followupChecks.some(c => (c.status === 'completed') !== !!c.result.trim())) {
            return this.$message.warning('请核对检查状态，已完成的项目需填写结果，有结果的项目请选择已完成。');
        }
        const payload = this.getRoundPayload();
        const {reportId, expectedVersion} = payload;
        if (!reportId || !payload.conclusion || !this.cloudAvailable || this.progressBusy) return;
        const attempt = Symbol();
        this.careUpdateRequest = attempt;
        this.careUpdate = null;
        try {
            const {data} = await clinicalPost('report-advice-update', {
                ...payload, consentAccepted: true,
            });
            if (this.careUpdateRequest !== attempt || reportId !== this.md_reportData.report_id ||
                expectedVersion !== (this.publication?.version || 0)) return;
            const unchanged = JSON.stringify(payload) === JSON.stringify(this.getRoundPayload());
            if (data.round) this.rememberRound(data.round);
            if (!unchanged) {
                this.$message.info('评估内容已更新，请重新生成建议。');
                return;
            }
            this.careUpdate = {...data.data};
        } catch (err) {
            if (this.careUpdateRequest === attempt) {
                const detail = err.response?.data?.detail;
                if (detail?.round) this.rememberRound(detail.round);
                this.$message.error(detail?.message || detail || '暂时无法更新患者建议');
            }
        } finally {
            if (this.careUpdateRequest === attempt) this.careUpdateRequest = null;
        }
    },
    rememberRound(round) {
        if (this.diagnosticRounds[0]?.revision === round.revision) this.diagnosticRounds.splice(0, 1, round);
        else this.diagnosticRounds.unshift(round);
    },
    async downloadReportImage(source) {
        const reportId = this.md_reportData.report_id;
        try {
            const {data} = await clinicalGet('report-images/' + encodeURIComponent(reportId), {source});
            const link = document.createElement('a');
            link.href = 'data:application/octet-stream;base64,' + data.data.base64;
            link.download = (source === 'submitted' ? '患者提交胸片.' : '本次分析胸片.') + data.data.extension;
            link.click();
        } catch (err) {
            this.$message.error(err.response?.data?.detail || '无法读取原始影像');
        }
    },
    async loadReportSubmission() {
        if (this.originalSubmissionLoading) return;
        const reportId = this.md_reportData.report_id;
        this.originalSubmissionLoading = true;
        try {
            const {data} = await clinicalGet('report-submission/' + encodeURIComponent(reportId));
            if (this.md_reportData.report_id === reportId) this.originalSubmission = data.data;
        } catch (err) {
            this.$message.error(err.response?.data?.detail || '无法读取患者原始提交');
        } finally {
            this.originalSubmissionLoading = false;
        }
    },
    applyCareUpdate(change) {
        if (this.linkSaving || this.careUpdate?.[change.key] !== change.value) return;
        const field = careUpdateFields.find(item => item.key === change.key);
        if (!field) return;
        let text = change.value;
        if (field.model === 'doctorAdvice') {
            const selected = (this.careDraft?.sources || [])
                .filter(source => this.guidelineSourceIds.includes(source.id) && !text.includes(source.draft));
            text = [text, ...selected.map(source => source.draft)].join('\n\n');
            if (text.length > 4000) {
                this.$message.warning('合并指南依据后超过4000字，请先精简建议。');
                return;
            }
        }
        this[field.model] = text;
        delete this.careUpdate[change.key];
        this.linkConfirmed = false;
    },
    async linkReport() {
        if (this.incompleteProgress) return this.$message.warning(this.incompleteProgress);
        if (!this.linkConfirmed || !this.careDraft || this.progressBusy) return;
        this.linkSaving = true;
        try {
            const {data} = await associateDiagnosisReport(this.md_reportData.report_id, this.linkPatientId.trim(), {
                confirmed: true, conclusion: this.doctorConclusion.trim(), advice: this.doctorAdvice.trim(),
                temporary: !this.linkPatientId.trim(), patientSummary: this.patientSummary.trim(),
                diagnosticDirections: this.diagnosticDirections.trim(),
                expectedVersion: this.publication?.version || 0,
                guidelineSourceIds: this.guidelineSourceIds,
                progress: this.getProgressPayload(), followup: this.careFollowup.trim(),
            });
            if (data.code !== 0) throw new Error(data.msg);
            this.linkedRecord = data.medrecId ? {medrec_id: data.medrecId} : null;
            this.publication = {version: data.version, patient_id: this.linkPatientId,
                conclusion: this.doctorConclusion.trim(), advice: this.doctorAdvice.trim(), guideline_sources: data.guideline_sources || [],
                diagnostic_status_label: data.diagnostic_status_label,
                patient_explanation: data.patient_explanation || { summary: this.patientSummary.trim(), directions: this.diagnosticDirections.trim() }};
            if (data.round) this.diagnosticRounds.unshift(data.round);
            this.resetCareUpdate();
            this.careDraft = null;
            this.guidelineSourceIds = [];
            this.linkConfirmed = false;
            this.$message.success(data.msg);
            this.$emit('report-updated', { reportId: this.md_reportData.report_id, medrecId: data.medrecId });
        } catch (err) {
            this.$message.error(err.response?.data?.detail || err.message || '关联失败');
        } finally {
            this.linkSaving = false;
        }
    }
},  
mounted() {
    if (this.embeddedReportId) {
        this.openHistoricalEvidence(this.embeddedReportId);
        return;
    }
    this.md_pageLoad();
    if (this.$route?.query?.request) this.loadClinicalRequest(this.$route.query.request);
    if (this.$route?.query?.report) this.openHistoricalEvidence(this.$route.query.report);
    if (this.$route?.query?.patient && !this.$route?.query?.request && !this.$route?.query?.report) {
        clinicalGet('patients/' + encodeURIComponent(this.$route.query.patient))
            .then(({data}) => { if (!this.selectedPatientId && !this.md_analyzing) this.selectPatient(data.data); })
            .catch(error => this.$message.warning(error.response?.data?.detail || '无法加载患者档案'));
    }
},
beforeUnmount() {
    ++this.imageReadId;
    ++this.pickerSequence;
    ++this.patientSuggestionSequence;
    this.stopReviewStream();
    this.screeningController?.abort();
}
    

};

</script>
<template>
  <div :class="embeddedReportId ? 'embedded-report' : 'mmads-page screening-page'">
    <template v-if="!embeddedReportId">
      <header class="mmads-page-header">
        <div><h1>机器辅诊</h1><p>结合胸片和主诉生成结构化筛查证据。</p></div>
        <div class="mmads-actions">
          <el-tag v-if="md_userRole" class="usage-role" type="info">当前身份：{{ {doctor:'医师', admin:'管理员', patient:'患者', doctor_pending:'医师资质待审核'}[md_userRole] || '未确认' }}</el-tag>
          <el-button v-if="recentReport" plain @click="openSavedReport(recentReport.report_id)">最近分析结果</el-button>
          <el-button @click="openReportHistory">历史报告</el-button>
        </div>
      </header>
      <div class="screening-intake" :inert="md_analyzing || undefined" :aria-busy="md_analyzing">
        <div class="screening-inputs">
          <section class="mmads-panel screening-card" aria-labelledby="screening-patient-heading">
            <div class="section-heading"><h2 id="screening-patient-heading">患者资料</h2></div>
            <div class="patient-info" aria-label="患者基本信息">
              <div class="patient-lookup">
                <label>患者账号</label>
                <el-button type="primary" plain :disabled="requestProcessed || !!selectedPatientId || !!requestId || md_analyzing || md_userRole !== 'doctor'" @click="openPatientPicker('intake')">{{ selectedPatientId ? `已选择：${patientLookup}` : '按姓名搜索注册患者' }}</el-button>
                <small v-if="!selectedPatientId && !requestId">临时就诊可直接填写基本信息。</small>
                <small v-if="requestId">已载入患者提交的检查请求</small>
                <small v-else-if="selectedPatientId">已自动填写患者姓名、性别、年龄和健康史。</small>
                <el-button v-if="selectedPatientId && !requestId && !requestProcessed" link type="primary" :disabled="md_analyzing || imageReading" @click="resetIntake">更换患者（清空本次填写）</el-button>
                <el-button v-if="requestProcessed" link type="primary" @click="resetIntake">开始新检查</el-button>
              </div>
              <div class="patient-field patient-field-name">
                <label for="screening-patient-name">患者姓名</label>
                <el-autocomplete id="screening-patient-name" v-model="md_patient_name"
                  class="patient-field-control" placeholder="输入姓名，搜索关联患者和历史检查" size="large"
                  :fetch-suggestions="suggestPatients" :debounce="250" :trigger-on-focus="false"
                  :disabled="!!selectedPatientId || requestProcessed || md_analyzing" @select="selectNameSuggestion">
                  <template #default="{item}">
                    <div><strong>{{ item.value }}</strong> <small>{{ item.historical ? '未关联账号' : item.username }}</small></div>
                    <small>{{ item.historical ? '历史检查' : (item.last_checked_at ? '曾经检查' : '已关联') }} · {{ item.sex || '性别待填' }} · {{ item.age || '年龄待填' }}<template v-if="item.historical && item.last_checked_at"> · {{ new Date(item.last_checked_at * 1000).toLocaleDateString('zh-CN') }}</template></small>
                  </template>
                </el-autocomplete>
              </div>
              <div class="patient-field">
                <label for="screening-patient-sex">性别</label>
                <el-select id="screening-patient-sex" v-model="md_patient_sex"
                  class="patient-field-control" placeholder="请选择" size="large" aria-label="性别" :disabled="!!selectedPatientId || requestProcessed">
                  <el-option label="男" value="男" />
                  <el-option label="女" value="女" />
                </el-select>
              </div>
              <div class="patient-field">
                <label for="screening-patient-age">年龄</label>
                <el-input id="screening-patient-age" v-model="md_patient_age"
                  class="patient-field-control" placeholder="请输入年龄" size="large" :disabled="!!selectedPatientId || requestProcessed" />
              </div>
              <div class="patient-lookup">
                <label for="screening-patient-history">既往病史 / 过敏史</label>
                <el-input id="screening-patient-history" v-model="patientHistory" type="textarea" :rows="2" maxlength="2000"
                  :readonly="!!selectedPatientId || requestProcessed" placeholder="选择患者后自动带入，或由医师填写临时档案" />
              </div>
            </div>
          </section>
          <section class="mmads-panel screening-card" aria-labelledby="screening-complaint-heading">
            <div class="section-heading">
              <h2 id="screening-complaint-heading">主诉与病程</h2>
              <el-radio-group v-model="md_text_language" :disabled="requestProcessed" aria-label="主诉语言">
                <el-radio value="zh">中文</el-radio>
                <el-radio value="en">英文</el-radio>
              </el-radio-group>
            </div>
            <el-input v-model="md_input" type="textarea" :rows="3" aria-label="患者主诉"
              :placeholder="md_text_language === 'en' ? 'Example: Sudden chest pain for 2 days, shortness of breath, denies fever.' : '例如：右胸受撞击后胸痛、气短2天，否认发热，血氧95%。'"
              :disabled="requestProcessed" @keyup.ctrl.enter="addRow()" />
            <div class="complaint-action mmads-actions">
              <small>输入框中的内容会随本次检查一起分析。</small>
              <el-button plain :disabled="requestProcessed || !md_input.trim()" @click="addRow()">添加主诉</el-button>
            </div>
            <ol v-if="text_table.length" class="complaint-list" aria-label="已添加的主诉">
              <li v-for="(row, index) in text_table" :key="index">
                <span>{{ row.text }}</span>
                <el-button link type="danger" :aria-label="'删除第 ' + (index + 1) + ' 条主诉'" :disabled="requestProcessed" @click="deleteRow(index)">删除</el-button>
              </li>
            </ol>
          </section>
        </div>

        <section class="mmads-panel screening-card screening-image" aria-labelledby="screening-image-heading">
          <div class="section-heading"><h2 id="screening-image-heading">胸片与分析</h2></div>
          <div class="image-source-preview" :class="{ 'has-image': md_img_base64String }">
            <el-image v-if="imagePreview" :src="imagePreview" fit="contain" alt="所选胸片预览"
              :preview-src-list="[imagePreview]" />
            <span v-else>胸片预览</span>
          </div>
          <div class="image-source-section">
            <input type="file" id="imgSelect" ref="md_imgShow" hidden
              accept=".jpg,.jpeg,.png,.webp,.bmp,.dcm,.dicom" aria-label="上传胸片" @change="handleFileChange" />
            <div class="image-source-actions">
              <el-button type="primary" plain :disabled="md_analyzing || requestProcessed || md_userRole !== 'doctor'" @click="openFilePicker">
                <el-icon><Upload /></el-icon>选择文件
              </el-button>
              <el-button plain :disabled="md_analyzing || requestProcessed || imageReading || md_userRole !== 'doctor'" @click="cameraVisible = true">
                <el-icon><Camera /></el-icon>摄像头拍摄
              </el-button>
            </div>
            <div class="image-source-meta" aria-live="polite">
              <span v-if="imageReading">正在读取图片…</span>
              <template v-else-if="imageName">
                <span :title="imageName">{{ imageName }}</span>
                <el-button link type="primary" :disabled="md_analyzing || requestProcessed" @click="clearSelectedImage">移除</el-button>
              </template>
              <span v-else>普通图片或未压缩 CR/DX DICOM，最大 12 MiB</span>
            </div>
            <div v-if="imageQualityError" class="image-quality error" role="alert">{{ imageQualityError }}</div>
            <div v-if="imageQuality" class="image-quality">
              <strong>{{ imageQuality.format }} · {{ imageQuality.width }}×{{ imageQuality.height }}</strong>
              <p v-if="imageQuality.quality.warnings.length">技术质量提示：{{ imageQuality.quality.warnings.join('；') }}</p>
              <p v-else>技术指标未发现明显异常，仍需人工核对。</p>
              <el-checkbox v-model="chestConfirmed" :disabled="requestProcessed">已核对胸片类型、清晰度和患者归属</el-checkbox>
              <div><el-checkbox v-model="localMedGemma" :disabled="requestProcessed">本地生成 MedGemma 胸片描述</el-checkbox></div>
              <small v-if="localMedGemma">本机读片约需一分钟。发起会诊时，影像线索会自动带入。</small>
              <div v-if="requestOriginalImage && requestOriginalImage !== md_img_base64String" class="image-replacement">
                <label for="image-use-note">影像替换或未使用原因</label>
                <el-input id="image-use-note" v-model="imageUseNote" maxlength="500" placeholder="可填写原因，患者原始提交会保留" />
              </div>
            </div>
          </div>
          <div class="start-screening">
            <el-button class="image-analyze-button" type="primary" size="large" :loading="md_analyzing"
              :disabled="!intakeReportId && (imageReading || !!pendingMode || md_userRole !== 'doctor' || (!!md_img_base64String && (!imageQuality || !chestConfirmed)))" @click="getResult">
              <el-icon><Promotion /></el-icon>{{ intakeReportId ? '查看本次分析结果' : '一键分析' }}
            </el-button>
            <small v-if="requestProcessed" class="saved-intake-note">本次结果已保存，点击可直接查看。</small>
          </div>
        </section>
      </div>
      <div v-if="md_analyzing" ref="localScreeningProgress" class="local-screening-progress">
        <ScreeningPipeline :execution="screeningExecution" />
      </div>
    </template>

    <ChestImageCamera v-if="cameraVisible" @close="cameraVisible = false" @capture="useCameraImage" />
    <el-dialog v-model="patientPickerVisible" title="搜索注册患者" width="min(680px,95vw)" append-to-body>
      <div class="picker-search">
        <el-input v-model="pickerQuery" placeholder="输入患者姓名，也可按账号查找" clearable @input="loadPickerPatients" @keyup.enter="loadPickerPatients" />
        <el-button type="primary" :loading="pickerLoading" :disabled="!pickerQuery.trim()" @click="loadPickerPatients">搜索</el-button>
      </div>
      <p v-if="pickerError" role="alert" class="picker-error">{{ pickerError }}</p>
      <p v-if="!pickerQuery.trim()">输入姓名后，请用账号、性别或年龄核对同名患者。</p>
      <p v-else-if="!pickerLoading && !pickerPatients.length">未找到你可访问的注册患者。可以发起关联申请，或让患者从「我的检查」提交资料。</p>
      <div class="picker-list" v-loading="pickerLoading">
        <button v-for="patient in pickerPatients" :key="patient.patient_id" type="button" :aria-pressed="pickerChoice?.patient_id === patient.patient_id" @click="pickerChoice = patient">
          <strong>{{ patient.patient_name }}</strong><span>{{ patient.username || patient.patient_id }} · {{ patient.sex || '未知' }} · {{ patient.age || '年龄未填写' }}</span><b>{{ pickerChoice?.patient_id === patient.patient_id ? '已选' : '选择' }}</b>
        </button>
      </div>
      <el-button v-if="pickerPatients.length" type="primary" :disabled="!pickerChoice" @click="choosePickerPatient(pickerChoice)">确认患者身份</el-button>
      <section class="picker-invite">
        <h4>关联新患者</h4><p>输入患者登录账号或患者编号，由患者本人同意后即可读取健康档案并发布报告。</p>
        <div class="picker-search"><el-input v-model="inviteAccount" placeholder="患者登录账号或编号" maxlength="128" @keyup.enter="sendPatientInvite" /><el-button :loading="inviteSending" :disabled="!inviteAccount.trim()" @click="sendPatientInvite">发送关联申请</el-button></div>
        <p v-if="inviteMessage" role="status">{{ inviteMessage }}</p>
      </section>
    </el-dialog>
    <el-dialog v-model="reportHistoryVisible" title="历史报告" width="min(920px, 96vw)">
      <form class="history-filters" @submit.prevent="loadReportHistory()">
        <el-input v-model="reportHistoryQuery" clearable maxlength="100" aria-label="搜索报告" placeholder="患者姓名或报告编号" :disabled="reportHistoryLoading" @clear="loadReportHistory()" />
        <el-select v-model="reportHistoryState" aria-label="关联状态" :disabled="reportHistoryLoading" @change="loadReportHistory()">
          <el-option label="全部状态" value="all" />
          <el-option label="待复核" value="pending" />
          <el-option label="临时报告已出具" value="published" />
          <el-option label="已关联" value="linked" />
        </el-select>
        <el-button native-type="submit" :loading="reportHistoryLoading">搜索</el-button>
      </form>
      <el-table :data="reportHistory" v-loading="reportHistoryLoading" empty-text="暂无报告">
        <el-table-column prop="created_at" label="时间" min-width="145" />
        <el-table-column prop="patient_name" label="姓名" min-width="90" />
        <el-table-column label="筛查摘要" min-width="160">
          <template #default="{ row }">
            <el-popover placement="top-start" :width="420" trigger="click" popper-class="history-summary-popover">
              <template #reference>
                <span class="history-summary-cell" tabindex="0">{{ (row.final_diagnosis || '').slice(0, 60) }}{{ (row.final_diagnosis || '').length > 60 ? '…' : '' }}</span>
              </template>
              <div class="history-summary-full">{{ row.final_diagnosis || '无摘要' }}</div>
            </el-popover>
          </template>
        </el-table-column>
        <el-table-column label="病历状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.state === 'linked' ? 'success' : row.state === 'pending' ? 'warning' : 'info'">
              {{ {linked: '已关联', pending: '待复核', published: '临时报告已出具', archive: '存档'}[row.state] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="155">
          <template #default="{ row }">
            <el-button link :loading="openingReportId === row.report_id" @click="openHistoricalEvidence(row.report_id)">打开报告</el-button>
            <el-button link @click="exportPDF(row.report_id)">导出 PDF</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-if="reportHistoryTotal > 10" class="history-pagination" layout="total, prev, pager, next"
        :disabled="reportHistoryLoading" :current-page="reportHistoryPage" :page-size="10"
        :total="reportHistoryTotal" @current-change="loadReportHistory" />
    </el-dialog>
    <el-dialog v-model="md_resultFormVisible" title="筛查证据与 AI 复核" width="min(1020px, 95vw)" :append-to-body="!!embeddedReportId" @closed="dismissEmbeddedReport">
      <p class="evidence-intro">这里用于核对胸片、主诉原文和 AI 的证据引用。核对后，进入医师复核编写患者能读懂的正式说明。</p>
      <EvidenceWorkbench
        v-if="md_resultFormVisible && evidenceReport"
        :key="evidenceReport.report_id"
        :evidence="evidence"
        :alignment="evidenceReport.alignment || []"
        :text-summary="evidenceReport.text_summary || ''"
        :model-versions="evidenceReport.model_versions || {}"
        :regional-fusion="evidenceReport.regional_fusion"
        :local-medgemma="evidenceReport.local_medgemma"
        :image="submittedImage"
        :image-info="evidenceReport.image_info"
        :heatmap="evidenceReport.heatmap_image"
        :candidate-image="evidenceReport.candidate_image || ''"
        :attention-image="evidenceReport.attention_image || ''"
        :complaint="evidenceReport.symptoms_text"
        :patient-history="evidenceReport.patient_history || ''"
        :warning="evidenceWarning"
        :elapsed="localElapsed"
        :cloud-available="cloudAvailable"
        :cloud-configured="cloudConfigured"
        :cloud-authorized="cloudAuthorized"
        :publication="publication"
        :review="reviewResult"
        :review-mode="reviewMode"
        :saved-reviews="savedReviews"
        :pending-mode="pendingMode"
        :review-stage="reviewStage"
        :reconnect-mode="reviewReconnectMode"
        @review="requestEvidenceReview"
        @view-review="viewSavedReview"
        @reconnect="watchReview(evidenceReport.report_id, reviewReconnectMode)"
      />
      <template #footer>
        <el-button @click="md_resultFormVisible=false">关闭</el-button>
        <el-button v-if="evidenceReport" type="primary" @click="viewFullReport">{{ publication ? (isTemporaryPublication ? '查看临时报告' : '查看正式报告') : '进入医师复核' }}</el-button>
      </template>
    </el-dialog>

<el-dialog v-model="md_fullReportVisible" :title="publication ? (isTemporaryPublication ? '临时就诊报告与修订' : '正式报告与修订') : '编写患者诊疗说明'" width="min(1180px, 96vw)" :close-on-click-modal="false" :append-to-body="!!embeddedReportId" @closed="dismissEmbeddedReport">
    <div id="report-content" class="report-sheet">
        <!-- 报告头部 -->
        <div style="text-align: center; border-bottom: 2px solid #333; padding-bottom: 15px;">
            <h2 style="margin: 0;">{{ publication ? (isTemporaryPublication ? '医师临时就诊报告（未关联患者）' : '医师正式报告') : 'AI 辅助筛查报告（草稿）' }}</h2>
            <p>{{ publication ? (isTemporaryPublication ? `已出具第 ${publication.version} 版（临时就诊，未关联患者，患者端不可见）` : `已发布第 ${publication.version} 版`) : '尚未发布，医生确认结论后患者方可查看' }}</p>
            <p style="color: #666; margin: 5px 0;">
                报告编号: {{ md_reportData.report_id }} | 
                生成时间: {{ md_reportData.created_at }}
            </p>
        </div>
        
        <!-- 报告信息卡（病历本式方格） -->
        <div class="report-meta-grid">
            <div class="report-field">
                <span class="k">患者姓名</span>
                <span class="v">{{ md_reportData.patient_name || '未提供' }}</span>
            </div>
            <div class="report-field">
                <span class="k">性别</span>
                <span class="v">{{ md_reportData.patient_sex || '未提供' }}</span>
            </div>
            <div class="report-field">
                <span class="k">年龄</span>
                <span class="v">{{ /^\d+$/.test(md_reportData.patient_age) ? md_reportData.patient_age + ' 岁' : md_reportData.patient_age || '未提供' }}</span>
            </div>
            <div class="report-field report-field-doctor">
                <span class="k">报告医生</span>
                <span class="v">{{ md_reportData.doctor_name }}</span>
            </div>
            <div class="report-field report-field-doctor">
                <span class="k">所属医院</span>
                <span class="v">{{ md_reportData.doctor_hospital || '未填写' }}</span>
            </div>
            <div class="report-field report-field-doctor">
                <span class="k">科室</span>
                <span class="v">{{ md_reportData.doctor_department || '未填写' }}</span>
            </div>
            <div class="report-field report-field-doctor">
                <span class="k">联系电话</span>
                <span class="v">{{ md_reportData.doctor_phone || '未填写' }}</span>
            </div>
        </div>
        
        <section class="record-link" aria-labelledby="care-title">
            <header class="care-header">
                <h4 id="care-title">医师复核与发布</h4>
                <ol v-if="canAssociate" class="care-steps">
                    <li v-for="(step, i) in ['本地筛查', '医师研判', '检查与复评', '报告发布']" :key="step"
                      :class="{ done: i < carePhase, active: i === carePhase }" :aria-current="i === carePhase ? 'step' : undefined">
                      <span aria-hidden="true">{{ i < carePhase ? '✓' : i + 1 }}</span> {{ step }}
                    </li>
                </ol>
            </header>
            <div v-if="publication" class="published-conclusion">
                <p><strong>{{ isTemporaryPublication ? `已出具临时报告第 ${publication.version} 版（未关联患者）` : `已发布第 ${publication.version} 版` }}</strong> · {{ publication.diagnostic_status_label || publication.conclusion }}</p>
                <p v-if="publication.diagnostic_status_label">{{ publication.conclusion }}</p>
                <p>{{ publication.advice || '未填写医师建议' }}</p>
                <a v-for="source in publication.guideline_sources" :key="source.id" :href="source.url"
                  target="_blank" rel="noopener noreferrer">{{ source.source }} · {{ source.section }} · {{ source.title }}</a>
            </div>
            <router-link v-if="linkedRecord && !embeddedReportId" :to="{name: 'MedicalRecordInner', query: {medrecId: linkedRecord.medrec_id}}">打开已关联病历</router-link>
            <div v-if="canAssociate" class="care-body care-columns">
              <div class="care-editor">
                <div class="care-section">
                    <label for="diagnostic-status">诊断状态</label>
                    <select id="diagnostic-status" class="diagnostic-select" v-model="diagnosticStatus" :disabled="progressBusy" @change="changeDiagnosticStatus">
                        <option v-for="(label, status) in diagnosticStatuses" :key="status" :value="status">{{ label }}</option>
                    </select>
                    <label v-if="diagnosticStatus !== 'no_abnormality'" for="standard-condition">指南核对病种（可选）</label>
                    <select v-if="diagnosticStatus !== 'no_abnormality'" id="standard-condition" class="diagnostic-select"
                      v-model="standardCondition" :disabled="progressBusy" @change="changeDiagnosticStatus">
                        <option value="">从评估中匹配</option>
                        <option v-for="condition in ['成人社区获得性肺炎', '慢性阻塞性肺疾病', '肺结核', '疑似肺癌']"
                          :key="condition" :value="condition">{{ condition }}</option>
                    </select>
                    <label for="care-conclusion">本次医师评估</label>
                    <el-input id="care-conclusion" v-model="doctorConclusion" type="textarea" :rows="2" maxlength="4000"
                      :disabled="progressBusy" placeholder="填写核对后的评估，诊断尚不确定时可写明待确认事项。" @input="careUpdate=null; invalidateCareDraft()" />
                    <div class="care-actions">
                        <el-button type="primary" :loading="careLoading" :disabled="!doctorConclusion.trim() || linkSaving || !!careDraft" @click="saveCareDiagnosis">
                          {{ careDraft ? '已保存评估' : diagnosticStatus === 'confirmed' ? '保存评估并查指南' : '保存评估' }}
                        </el-button>
                    </div>
                </div>
                <details class="care-update" open>
                    <summary><strong>{{ {plan:'初诊方向与检查计划', reassess:'检查结果与综合复评', report:'报告说明与后续建议'}[diagnosticIntent] }}</strong></summary>
                    <p class="care-hint">{{ careStepHint }}</p>
                    <fieldset :disabled="progressBusy" class="diagnostic-fieldset">
                        <div v-if="directionOptions.length" class="care-actions">
                            <strong>会诊提出的方向</strong>
                            <el-button plain size="small" :disabled="progressBusy || selectedDirections.length >= 12"
                              @click="directionOptions.forEach(addDiagnosticDirection)">全部纳入待研判</el-button>
                        </div>
                        <article v-for="(direction, index) in directionOptions" :key="'ai-' + index" class="diagnostic-direction">
                            <strong>{{ direction.title }}</strong>
                            <p>{{ direction.basis }}</p>
                            <p>{{ direction.verification }} · {{ direction.evidence_ids?.join('、') }}</p>
                            <el-button plain size="small" :disabled="progressBusy || selectedDirections.length >= 12 || selectedDirections.some(item => item.title.trim() === direction.title)"
                              @click="addDiagnosticDirection(direction)">纳入研判</el-button>
                        </article>
                        <p v-if="selectedDirections.length" class="care-hint">
                          医师保留 {{ selectedDirections.filter(item => item.decision === 'retained').length }} 项 ·
                          待研判 {{ selectedDirections.filter(item => item.decision === 'undecided').length }} 项 ·
                          暂不考虑 {{ selectedDirections.filter(item => item.decision === 'deferred').length }} 项
                        </p>
                        <article v-for="(direction, index) in selectedDirections" :key="direction.id || index" class="diagnostic-direction">
                            <label :for="'direction-' + index">诊断方向</label>
                            <el-input :id="'direction-' + index" v-model="direction.title" maxlength="120" @input="changeDiagnosticProgress" />
                            <p v-if="direction.basis">{{ direction.basis }}</p>
                            <p v-if="direction.verification">{{ direction.verification }}</p>
                            <p v-if="direction.evidence_ids?.length" class="care-hint">证据 {{ direction.evidence_ids.join('、') }}</p>
                            <label :for="'decision-' + index">医师意见</label>
                            <select :id="'decision-' + index" class="diagnostic-select" v-model="direction.decision" @change="changeDiagnosticProgress">
                                <option value="undecided">待研判</option>
                                <option value="retained">保留</option>
                                <option value="deferred">暂不考虑</option>
                            </select>
                            <el-input v-model="direction.note" :aria-label="'方向 ' + (index + 1) + ' 的依据'" placeholder="填写取舍依据（可选）" maxlength="500" @input="changeDiagnosticProgress" />
                            <el-button link :disabled="progressBusy" @click="selectedDirections.splice(index, 1); changeDiagnosticProgress()">移除</el-button>
                        </article>
                        <el-button plain :disabled="progressBusy || selectedDirections.length >= 12" @click="addDiagnosticDirection()">添加医师方向</el-button>
                        <label for="diagnostic-plan">检查计划</label>
                        <el-input id="diagnostic-plan" v-model="checkPlan" type="textarea" :rows="2" maxlength="2000"
                          placeholder="填写拟安排的检查及目的" @input="changeDiagnosticProgress" />
                        <details v-for="(check, index) in followupChecks" :key="check.id || index" class="diagnostic-direction" open>
                            <summary>{{ check.title || '新增检查项目' }}</summary>
                            <div class="check-fields" @input="changeDiagnosticProgress">
                                <label>检查项目 <input v-model.trim="check.title" maxlength="120" /></label>
                                <label>检查目的 <input v-model.trim="check.purpose" maxlength="500" /></label>
                                <label>计划日期 <input v-model="check.planned_at" type="date" /></label>
                                <label>状态 <select v-model="check.status">
                                    <option value="planned">计划检查</option>
                                    <option value="completed">已完成</option>
                                    <option value="cancelled">已取消</option>
                                </select></label>
                                <label>结果日期 <input v-model="check.observed_at" type="date" /></label>
                                <label>资料来源 <input v-model.trim="check.source" maxlength="120" /></label>
                                <label class="check-result">检查结果 <textarea v-model.trim="check.result" maxlength="1000" rows="2" /></label>
                            </div>
                            <el-button link :disabled="progressBusy" @click="followupChecks.splice(index, 1); changeDiagnosticProgress()">移除项目</el-button>
                        </details>
                        <el-button plain :disabled="progressBusy || followupChecks.length >= 12" @click="addFollowupCheck()">添加检查项目</el-button>
                        <label for="care-followup">本轮检查结果或病情变化</label>
                        <el-input id="care-followup" v-model="careFollowup" type="textarea" :rows="3" maxlength="2000"
                          placeholder="可记录检查项目、时间、结果和医生观察" @input="changeDiagnosticProgress" />
                        <p v-if="cloudAvailable" class="care-hint">生成建议时会发送本轮与近期评估、诊断方向、检查记录及报告草稿，请填写去标识化文字。</p>
                        <p v-else class="care-hint">当前云端不可用，可以手动记录、复评并出具报告。</p>
                        <p v-if="diagnosticRounds.length > 8" class="care-hint">AI 会结合最近八轮和本次保留的方向。全部轮次可在下方查看。</p>
                        <div class="care-actions">
                            <el-button plain :loading="roundSaving" :disabled="!doctorConclusion.trim() || progressBusy" @click="saveDiagnosticRound">保存本轮记录</el-button>
                            <el-button v-if="cloudAvailable" type="primary" :loading="!!careUpdateRequest" :disabled="!doctorConclusion.trim() || progressBusy"
                              @click="requestCareUpdate">{{ diagnosticActionLabel }}</el-button>
                        </div>
                    </fieldset>
                        <div v-if="careUpdate" class="care-update-preview" aria-live="polite">
                            <p v-if="careUpdate.update_note">{{ careUpdate.update_note }}</p>
                            <ul v-if="careUpdate.direction_reviews?.length" class="direction-reviews">
                                <li v-for="(item, i) in careUpdate.direction_reviews" :key="i">
                                    <strong>{{ item.title }}</strong>
                                    <span>{{ {supports:'支持增加', weakens:'支持减弱', unclear:'仍待明确'}[item.effect] }}</span>
                                    <p>{{ item.reason }}</p>
                                    <p v-if="item.next">下一步核对 {{ item.next }}</p>
                                </li>
                            </ul>
                            <p v-if="careUpdate.no_check_reason">{{ careUpdate.no_check_reason }}</p>
                            <p v-if="careUpdate.missing" role="status">{{ careUpdate.missing }}</p>
                            <article v-for="change in careUpdateChanges" :key="change.key">
                                <strong>{{ change.label }}</strong>
                                <details v-if="change.current"><summary>查看原文字</summary><p>{{ change.current }}</p></details>
                                <p>{{ change.value }}</p>
                                <el-button size="small" plain :disabled="progressBusy" @click="applyCareUpdate(change)">采用这段</el-button>
                            </article>
                        </div>
                    <details v-if="diagnosticRounds.length" class="diagnostic-history">
                        <summary>历次记录（{{ diagnosticRounds.length }}）</summary>
                        <details v-for="round in diagnosticRounds" :key="round.revision" class="diagnostic-direction">
                            <summary>{{ new Date(round.created_at * 1000).toLocaleString() }} · {{ diagnosticStatuses[round.status] }}{{ round.source === 'publication' ? ' · 已发布' : '' }}</summary>
                            <p>{{ round.conclusion }}</p>
                            <ul v-if="round.directions.length">
                                <li v-for="(direction, index) in round.directions" :key="index">{{ direction.title }} · {{ {undecided:'待研判', retained:'保留', deferred:'暂不考虑'}[direction.decision] }} {{ direction.note }}</li>
                            </ul>
                            <p v-if="round.check_plan"><strong>检查计划</strong> {{ round.check_plan }}</p>
                            <p v-if="round.followup"><strong>本轮检查结果</strong> {{ round.followup }}</p>
                            <ul v-if="round.checks?.length">
                                <li v-for="check in round.checks" :key="check.id">{{ check.title }} · {{ {planned:'计划检查', completed:'已完成', cancelled:'已取消'}[check.status] }} {{ check.observed_at || check.planned_at }} {{ check.result }}</li>
                            </ul>
                            <p v-if="round.draft?.update_note"><strong>AI 复评</strong> {{ round.draft.update_note }}</p>
                            <p v-for="(item,i) in round.draft?.direction_reviews || []" :key="'review-'+i">{{ item.title }} · {{ item.reason }} {{ item.next }}</p>
                        </details>
                    </details>
                </details>
                <div class="care-section" aria-live="polite">
                    <div class="care-actions">
                        <el-button v-if="canImportPatientDraft" plain :disabled="linkSaving" @click="importReviewDraft">填入患者版会诊草稿</el-button>
                        <el-button link :disabled="linkSaving" @click="md_fullReportVisible=false; md_resultFormVisible=true">查看会诊或生成建议</el-button>
                    </div>
                    <label for="care-summary">本次检查说明</label>
                    <el-input id="care-summary" v-model="patientSummary" type="textarea" :rows="3" maxlength="4000" :disabled="linkSaving"
                      placeholder="用通俗的话说明检查发现、已确认的结论和仍需观察的问题" @input="linkConfirmed=false" />
                    <label for="care-directions">{{ diagnosticStatus === 'confirmed' ? '已明确的诊断及含义' : diagnosticStatus === 'no_abnormality' ? '检查范围与仍需关注的问题' : '可能的诊断方向与待确认事项' }}</label>
                    <el-input id="care-directions" v-model="diagnosticDirections" type="textarea" :rows="5" maxlength="4000" :disabled="linkSaving"
                      placeholder="每个方向单独一段，写明为什么考虑、还需要核对什么" @input="linkConfirmed=false" />
                    <p v-if="careDraft && !careDraft.sources.length && (standardCondition || diagnosticStatus === 'confirmed')" class="care-hint care-guideline-empty" role="status">指南提示：{{ careDraft.message }}</p>
                    <details v-if="careDraft && careDraft.sources.length && diagnosticStatus !== 'no_abnormality'" class="care-guidelines" open>
                    <summary>查看指南依据</summary><p class="care-hint">{{ careDraft.message }}</p>
                    <article v-for="source in careDraft.sources" :key="source.id" class="guideline-card">
                        <div><strong>{{ source.title }}</strong><p>{{ source.draft }}</p>
                            <a :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.source }}（{{ source.version }}）· {{ source.section }}</a>
                        </div>
                        <el-button size="small" :disabled="linkSaving" :type="guidelineSourceIds.includes(source.id) ? 'default' : 'primary'" plain
                          @click="guidelineSourceIds.includes(source.id) ? removeGuideline(source) : addGuideline(source)">
                          {{ guidelineSourceIds.includes(source.id) ? '移除引用' : '加入建议' }}
                        </el-button>
                    </article>
                    </details>
                    <label for="care-advice">接下来怎么办（给患者）</label>
                    <el-input id="care-advice" v-model="doctorAdvice" type="textarea" :rows="4" maxlength="4000"
                      :disabled="linkSaving" placeholder="写清下一步找谁核对、要带哪些资料、如何安排复查，以及哪些变化值得尽快就医。" @input="linkConfirmed=false" />
                    <div v-if="careDraft" class="care-actions">
                        <span v-if="linkPatientId"><strong>关联患者</strong> {{ linkPatientName || md_reportData.patient_name }}</span>
                        <span v-else>临时就诊 · 可直接出具报告</span>
                        <el-button v-if="!publication?.patient_id && !md_reportData.assigned_patient_id" plain :disabled="linkSaving"
                          @click="openPatientPicker('publish')">{{ linkPatientId ? '更换患者' : '按姓名搜索注册患者' }}</el-button>
                        <el-button v-if="linkPatientId && !publication?.patient_id && !md_reportData.assigned_patient_id" link :disabled="linkSaving"
                          @click="linkPatientId=''; linkPatientName=''; linkConfirmed=false">改为临时就诊</el-button>
                    </div>
                    <div v-if="careDraft" class="care-publish">
                        <el-checkbox v-model="linkConfirmed" :disabled="linkSaving">{{ linkPatientId ? '已核对说明及患者身份' : '已核对临时就诊说明' }}</el-checkbox>
                        <el-button type="primary" :loading="linkSaving" :disabled="progressBusy || !linkConfirmed || (!!guidelineSourceIds.length && !doctorAdvice.trim())"
                          @click="linkReport">{{ linkPatientId ? (diagnosticStatus === 'pending' || diagnosticStatus === 'awaiting_checks' ? '发布阶段说明' : '发布最终报告') : '出具临时报告' }}</el-button>
                        <small v-if="!linkConfirmed || (!!guidelineSourceIds.length && !doctorAdvice.trim())" class="publish-missing">
                          尚缺：{{ [!linkConfirmed ? (linkPatientId ? '勾选已核对说明及患者身份' : '勾选已核对临时就诊说明') : '', !!guidelineSourceIds.length && !doctorAdvice.trim() ? '填写医师建议' : ''].filter(Boolean).join('；') }}
                        </small>
                    </div>
                </div>
              </div>
              <PatientReportExplanation :conclusion="doctorConclusion" :summary="patientSummary" :directions="diagnosticDirections" :advice="doctorAdvice" preview />
            </div>
            <p v-else>存档报告可查看和导出 PDF。</p>
        </section>

        <details class="report-evidence"><summary>查看本次影像、主诉与 AI 筛查记录</summary>
        <section v-if="md_reportData.request_id" class="care-section">
            <el-button plain :loading="originalSubmissionLoading" @click="loadReportSubmission">查看患者原始提交</el-button>
            <div v-if="originalSubmission" class="diagnostic-direction">
                <p>{{ originalSubmission.submitted_at }} · {{ originalSubmission.profile.full_name }} · {{ originalSubmission.profile.sex }} · {{ originalSubmission.profile.age }}</p>
                <p>原始主诉 · {{ originalSubmission.complaint || '未填写' }}</p>
                <p v-if="originalSubmission.profile.history">提交时健康史 · {{ originalSubmission.profile.history }}</p>
            </div>
        </section>
        <!-- 1. 影像分析 -->
        <div style="margin: 15px 0; border: 1px solid #ddd; padding: 15px; border-radius: 6px;">
            <h4 style="margin-top: 0;">1. 影像分析结果</h4>
            <div style="display: flex; gap: 20px; flex-wrap: wrap;">
                <div style="flex: 1; min-width: 200px;">
                    <p><strong>影像类型：</strong>{{ md_reportData.image_type }}</p>
                    <template v-if="md_reportData.image_source">
                        <p>影像来源 · {{ {submitted:'使用患者原始提交', replaced:'使用医师替换影像', omitted:'本次未使用患者原图', uploaded:'使用医师上传影像', none:'本次没有影像'}[md_reportData.image_source.usage] }}</p>
                        <p v-if="md_reportData.image_source.note">{{ md_reportData.image_source.note }}</p>
                        <el-button v-if="md_reportData.image_source.submitted_sha256" link @click="downloadReportImage('submitted')">下载患者原图</el-button>
                        <el-button v-if="md_reportData.image_source.used_sha256 && md_reportData.image_source.usage !== 'submitted'" link @click="downloadReportImage('used')">下载本次分析原图</el-button>
                    </template>
                    <p v-if="md_reportData.image_info" :title="md_reportData.image_info.sha256">
                        <strong>文件指纹：</strong>{{ md_reportData.image_info.sha256.slice(0,12) }}
                        · {{ md_reportData.image_info.width }} × {{ md_reportData.image_info.height }}
                    </p>
                    <p><strong>ResNet18 肺炎分类参考分数：</strong>{{ md_reportData.resnet_score ?? '未分析' }}</p>
                    <p><strong>多类别定位：</strong>{{ md_reportData.lesion_location }}</p>
                    <p><strong>影像表现：</strong>{{ md_reportData.image_findings }}</p>
                </div>
                <div style="flex: 1; min-width: 200px; text-align: center;" v-if="md_reportData.image_preview || md_reportData.heatmap_image">
                    <el-image :src="md_reportData.image_preview || md_reportData.heatmap_image" style="max-height: 320px; max-width: 100%; border: 1px solid #ddd; border-radius: 4px;" fit="contain"/>
                    <p style="font-size: 12px; color: #666;">{{ md_reportData.image_preview ? '实际上传影像的本地预览' : '定位区域图' }}</p>
                    <el-image v-if="md_reportData.image_preview && md_reportData.heatmap_image" :src="md_reportData.heatmap_image" style="max-height: 320px; max-width: 100%;" fit="contain"/>
                    <p v-if="md_reportData.image_preview && md_reportData.heatmap_image">YOLO 待复核区域</p>
                    <el-image v-if="md_reportData.candidate_image" :src="md_reportData.candidate_image" style="max-height:320px;max-width:100%;" fit="contain" />
                    <p v-if="md_reportData.candidate_image">YOLO 低置信候选区域（需确认）</p>
                </div>
            </div>
        </div>
        
        <!-- 2. 症状解析 -->
        <div style="margin: 15px 0; border: 1px solid #ddd; padding: 15px; border-radius: 6px;">
            <h4 style="margin-top: 0;">2. 症状描述解析</h4>
            <p><strong>主诉：</strong>{{ md_reportData.symptoms_text }}</p>
            <p v-if="md_reportData.patient_history" style="white-space: pre-wrap"><strong>患者健康史：</strong>{{ md_reportData.patient_history }}</p>
            <p><strong>文本分析：</strong>{{ md_reportData.text_summary || md_reportData.extracted_symptoms || '未提取到匹配线索' }}</p>
        </div>
        
        <MultimodalAlignment :rows="md_reportData.alignment || []" />

        <!-- 3. 诊断结论 -->
        <div style="margin: 15px 0; border: 1px solid #ddd; padding: 15px; border-radius: 6px; background: #f0f7ff;">
            <h4 style="margin-top: 0;">3. AI 筛查记录</h4>
            <p><strong>本地摘要：</strong>{{ md_reportData.final_diagnosis }}</p>
            <p><strong>临床风险评估：</strong>
                <el-tag :type="md_reportData.severity === 'HIGH' ? 'danger' : md_reportData.severity === 'MEDIUM' ? 'warning' : 'info'">
                    {{ md_reportData.severity_display || md_reportData.severity }}
                </el-tag>
            </p>
            <p><strong>筛查依据：</strong>{{ md_reportData.reasoning }}</p>
        </div>
        
        <!-- 4. 处理建议 -->
        <div style="margin: 15px 0; border: 1px solid #ddd; padding: 15px; border-radius: 6px;">
            <h4 style="margin-top: 0;">4. AI 筛查复核要点</h4>
            <ul style="padding-left: 20px;">
                <li v-for="(item, index) in md_reportData.advice_list" :key="index">{{ item }}</li>
            </ul>
        </div>
        
        </details>
        <!-- 签名 -->
        <div style="margin-top: 30px; text-align: right; border-top: 1px solid #ddd; padding-top: 15px;">
            <p>报告医生签名：______________ &nbsp;&nbsp; 日期：______________</p>
            <p style="font-size: 12px; color: #999;">* 本报告由AI辅助生成，仅供参考，请以临床医生判断为准</p>
        </div>
    </div>
    
    <template #footer>
        <el-button @click="md_fullReportVisible=false; md_resultFormVisible=true">返回分析结果</el-button>
        <el-button @click="exportPDF()">导出详细报告</el-button>
        <el-button v-if="publication && publication.patient_id" type="primary" @click="exportPDF(md_reportData.report_id, 'patient')">导出患者版 PDF</el-button>
        <small v-if="isTemporaryPublication" style="color:#909399;margin-left:8px;">临时就诊报告未关联患者，不提供患者版 PDF</small>
    </template>
</el-dialog>

  </div>
</template>
<style scoped>
.evidence-intro { margin:0 0 .85rem; padding:.65rem .9rem; background:#f0f7fb; color:#214862; border-radius:.55rem; line-height:1.6; }
.report-sheet { padding:clamp(1rem,2.6vw,2rem) clamp(1rem,3vw,2.4rem); background:#fffefb; border:1px solid #dde4ea; border-left:4px solid #16718a; border-radius:.55rem; font:400 17px/1.7 "Songti SC","SimSun",system-ui,sans-serif; max-height:72vh; overflow-y:auto; color:#1d3040; box-shadow:0 1px 3px rgba(20,60,90,.06); }
.report-meta-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(9.5rem,1fr)); margin:1rem 0 1.1rem; border:1px solid #e3eaef; border-radius:.45rem; overflow:hidden; background:#fcfdfe; }
.report-field { display:grid; gap:.12rem; padding:.55rem .8rem; border-right:1px solid #e9eff3; border-bottom:1px solid #e9eff3; min-width:0; }
.report-field .k { font-size:.76rem; color:#6d8496; letter-spacing:.03em; }
.report-field .v { font-size:.98rem; font-weight:600; color:#173a4e; word-break:break-all; }
.report-field-doctor { background:#f6fbf8; }
.report-field-doctor .v { color:#146b52; }
.report-evidence { background:#fff; padding:.8rem 1rem; border:1px solid #d0e2eb; border-radius:.65rem; }
.report-evidence summary, .care-guidelines summary { cursor:pointer; color:#105778; font-weight:600; }
.care-columns { grid-template-columns:minmax(0,1.15fr) minmax(0,.85fr); align-items:start; }
.care-editor { display:grid; gap:.95rem; min-width:0; }
.care-editor :deep(.el-textarea__inner) { font:inherit; line-height:1.65; min-height:3.5rem; padding:.72rem .85rem; border-radius:.55rem; }
.care-guidelines { display:grid; background:#eaf5fa; padding:.65rem .75rem; border-radius:.55rem; }
.care-guidelines article { margin-top:.5rem; }
.care-guideline-empty { background:#fff6e5; border-left:3px solid #d99a2b; border-radius:.45rem; padding:.5rem .7rem; color:#7a4a00; }
.picker-list button[aria-pressed="true"] { border-color:#16718a; background:#e5f4fb; box-shadow:0 0 0 1px #16718a; }
@media (max-width:800px) { .care-columns { grid-template-columns:minmax(0,1fr); } }
.saved-intake-note { display:block; margin-top:.5rem; color:#38576b; line-height:1.45; }
.picker-search {display:flex;gap:.5rem; align-items:center;}
.picker-list {display:grid;gap:.45rem;max-height:300px;overflow:auto;margin:.8rem 0;}
.picker-list button {display:grid;grid-template-columns:1fr 1.5fr auto;align-items:center;gap:.5rem;text-align:left;background:#f6fafb;border:1px solid #d8e4e8;border-radius:6px;padding:.7rem;color:#244052;cursor:pointer;}
.picker-list button b {color:#16718a;}.picker-list button span {font-size:.85rem;color:#52616d;overflow-wrap:anywhere;}
.picker-invite {border-top:1px solid #d8e4e8;padding-top:.65rem;}.picker-invite h4 {margin:.2rem 0;}.picker-invite p {font-size:.88rem;line-height:1.5;}.picker-error {color:#b23030;}
.history-filters { display: grid; grid-template-columns: minmax(0, 1fr) 8rem auto; gap: .5rem; margin-bottom: .8rem; }
.history-pagination { margin-top: .8rem; }
.history-summary-cell { cursor: pointer; color: #216378; text-decoration: underline dotted; }
.history-summary-cell:hover { color: #12486a; }
.history-summary-full { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.6; font-size: .88rem; max-height: 18rem; overflow-y: auto; }
.publish-missing { display: block; color: #946318; font-size: .8rem; margin-top: .3rem; }
.record-link { margin:1rem 0; padding:0 0 1rem; border:1px solid #bfdae9; border-radius:.8rem; overflow:hidden; color:#17344c; background:#f5fbff; font-family:system-ui,sans-serif; }
.record-link > a, .record-link > p { margin:0 1rem; }
.care-header { background:linear-gradient(120deg,#122541,#144d66); color:#f2fbff; padding:1rem; }
.care-header h4 { margin:0 0 .7rem; font-size:1.05rem; }
.care-steps { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:.55rem; padding:0; margin:0; list-style:none; }
.care-steps li { border-top:2px solid #527386; padding-top:.45rem; color:#bed3df; font-size:.8rem; }
.care-steps li span { display:inline-grid; place-items:center; width:1.35rem; height:1.35rem; border-radius:50%; background:#345b73; color:#f2fbff; }
.care-steps li.done { border-color:#2fbdb3; }
.care-steps li.active { border-color:#7cf7ea; color:white; }
.care-steps li.active span { background:#72f1df; color:#113547; box-shadow:0 0 .6rem #54d8cd80; }
.published-conclusion { margin:0 1rem; padding:.75rem; background:white; border:1px solid #d1e3ee; border-radius:.6rem; }
.published-conclusion p { margin:.15rem 0; white-space:pre-wrap; }
.published-conclusion a { display:block; margin-top:.3rem; }
.care-body { padding:0 1rem; display:grid; gap:.95rem; }
.care-section { display:grid; gap:.55rem; }
.care-actions, .care-publish { display:flex; flex-wrap:wrap; gap:.55rem; align-items:center; }
.care-update { padding:.65rem .8rem; border:1px solid #d3e5ef; border-radius:.55rem; background:#f5fafc; }
.care-update summary { cursor:pointer; color:#245a72; }
.diagnostic-fieldset { min-width:0; margin:.65rem 0 0; padding:0; border:0; }
.diagnostic-fieldset label { display:block; margin:.65rem 0 .3rem; }
.diagnostic-select { width:100%; min-height:40px; padding:.4rem .65rem; border:1px solid #cedee9; border-radius:.45rem; background:#fff; color:#18394c; font:inherit; }
.diagnostic-direction { margin:.6rem 0; padding:.65rem; border:1px solid #d3e5ef; border-radius:.45rem; background:#fff; }
.diagnostic-direction p { margin:.35rem 0; white-space:pre-wrap; overflow-wrap:anywhere; }
.diagnostic-history { margin-top:.7rem; }
.check-fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:.5rem; }
.check-fields input, .check-fields select, .check-fields textarea { display:block; width:100%; padding:.4rem; border:1px solid #cedee9; border-radius:.35rem; font:inherit; }
.check-result { grid-column:1/-1; }
.care-update-preview article { margin:.55rem 0 0; padding:.55rem 0; border-top:1px solid #d3e5ef; }
.care-update-preview p { white-space:pre-wrap; overflow-wrap:anywhere; }
.direction-reviews { padding:0; list-style:none; }
.direction-reviews li { border-left:3px solid #438bb8; background:#fff; padding:.65rem .85rem; margin:.5rem 0; }
.direction-reviews span { color:#195478; margin-left:.65rem; font-size:.92em; }
.direction-reviews p { margin:.3rem 0 0; }
.care-hint, .guideline-card p { margin:.25rem 0; font-size:.9rem; line-height:1.5; }
.guideline-card { display:flex; justify-content:space-between; align-items:flex-start; gap:.65rem; background:white; border:1px solid #d1e3ee; border-left:3px solid #3597a9; border-radius:.55rem; padding:.7rem .8rem; }
.guideline-card a, .published-conclusion a { color:#0c5f83; font-size:.84rem; }
.care-publish { justify-content:space-between; border-top:1px solid #d3e5ef; padding-top:.55rem; }
@media (max-width:560px) { .care-steps { gap:.3rem; } .care-steps li span { display:grid; margin-bottom:.25rem; } .guideline-card { flex-wrap:wrap; } }
.screening-page { padding-bottom:24px; }
.screening-intake { display:grid; grid-template-columns:minmax(0,1.35fr) minmax(0,1fr); gap:14px; align-items:start; }
.screening-inputs { display:grid; gap:14px; min-width:0; }
.screening-card { padding:13px 15px 15px; }
.usage-role { font-weight:500; }
.section-heading { display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px 10px; margin-bottom:10px; }
.section-heading h2 { margin:0; font-size:var(--mm-section,19px); line-height:1.35; }
.section-heading :deep(.el-radio) { margin-right:12px; }
.patient-info { display:flex; flex-wrap:wrap; gap:10px; }
.patient-field { display:grid; flex:1 1 88px; min-width:0; align-content:start; gap:5px; }
.patient-field-name { flex:2.4 1 180px; }
.patient-field label,.patient-lookup label,.record-link label { color:#394e6a; font-size:var(--mm-meta,14px); font-weight:650; }
.patient-field-control { width:100%; }
.patient-lookup { flex:1 1 100%; display:flex; flex-wrap:wrap; align-items:center; gap:7px; min-width:0; }
.patient-lookup > label[for] { flex-basis:100%; }
.patient-lookup > small { flex-basis:100%; color:#546783; white-space:pre-wrap; overflow-wrap:anywhere; font-size:var(--mm-meta,14px); }
.patient-lookup :deep(.el-button) { margin:0; max-width:100%; }
.patient-lookup :deep(.el-button span) { overflow:hidden; text-overflow:ellipsis; }
.complaint-action { justify-content:space-between; margin-top:8px; }
.complaint-action small { color:#546783; font-size:var(--mm-meta,14px); }
.complaint-list { margin-top:9px; padding-left:27px; border-top:1px solid #e0e8f2; }
.complaint-list li { padding:5px 0; color:#546783; overflow-wrap:anywhere; }
.complaint-list li span { color:#162843; white-space:pre-wrap; }
.complaint-list :deep(.el-button) { margin-left:8px; }
.record-link { display:grid; gap:.7rem; }
.image-quality { padding:8px; background:#f1f5fb; border-radius:6px; font-size:var(--mm-meta,14px); line-height:1.45; color:#334865; overflow-wrap:anywhere; }
.image-quality.error { color:#a32b2b; background:#fff0ee; }
.image-source-section { margin-top:10px; }
.image-source-actions { display:flex; flex-wrap:wrap; gap:8px; }
.image-source-actions .el-button { margin:0; }
.image-source-actions .el-icon,.image-analyze-button .el-icon { margin-right:6px; }
.image-source-meta { display:flex; gap:7px; align-items:center; min-height:30px; margin-top:2px; color:#546783; font-size:var(--mm-meta,14px); }
.image-source-meta span { min-width:0; overflow:hidden; text-overflow:ellipsis; }
.image-source-preview { display:grid; place-items:center; overflow:hidden; height:clamp(135px,18vw,250px); border:1px dashed #b9c9e0; border-radius:8px; background:#f4f7fc; color:#546783; font-size:13px; }
.image-source-preview.has-image { border-style:solid; background:#172238; }
.image-source-preview :deep(.el-image) { width:100%; height:100%; min-height:0; }
.start-screening { border-top:1px solid #e0e8f2; padding-top:10px; margin-top:8px; }
.image-analyze-button { width:100%; }
.local-screening-progress { margin-top:14px; scroll-margin-block:14px; }
@media (max-width:850px) { .screening-intake { grid-template-columns:minmax(0,1fr); } }
</style>
