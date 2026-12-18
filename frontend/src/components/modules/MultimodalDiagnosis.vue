<script>
import { Star, Opportunity, Promotion, Document, Setting } from "@element-plus/icons-vue";
import 'element-plus/dist/index.css';
import "@/assets/css/file_input.css";
import "@/assets/css/colorful_div.css";
import { getUserInfo, getCookie, multimodalDiagnosisSubmitTask, exportReportPDF, getDiagnosisReports, getDiagnosisReportEvidence, associateDiagnosisReport, searchKnownPatients, queueDiagnosisReview, followDiagnosisReview } from '@/api/api';
import { errHandle, successHandle } from  "@/utils/tools";
import EvidenceWorkbench from './EvidenceWorkbench.vue';

export default
{
    name:'MultimodalDiagnosis',
    compilerOptions: 
    {
      isCustomElement: tag => tag === 'nobr'
    },
    components:
    {
      EvidenceWorkbench,
      "Star":Star,
      "Opportunity":Opportunity,
      "Promotion":Promotion,
      "Document":Document,
      "Setting":Setting
    },
    data()
    {
      return{
        md_userId:'',
        md_userType:-1,  
        md_userTypeText:'',  
        md_input:'',
        md_resultFormVisible:false,
        md_img_base64String:'',
        md_el_avatar_01_src:'/images/null_avatar.jpg',
        md_text_language:'zh',
        text_table: [],  
        md_analyzing: false,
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
        linkConfirmed: false,
        linkSaving: false,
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
    methods: {
    md_pageLoad() {
        this.md_userId = getCookie('userId');
        
        getUserInfo(this.md_userId).then((res) => {
            this.md_userType = res.data.userInfo.userType;
            if (this.md_userType == 0) this.md_userTypeText = '管理员';
            else if (this.md_userType == 1) this.md_userTypeText = '医生';
            else this.md_userTypeText = '医生';
            
            this.md_doctor_name = res.data.userInfo.userName || '医生';
            this.md_doctor_hospital = res.data.userInfo.userFrom || '';
            this.md_doctor_phone = res.data.userInfo.userContact || '';
            this.md_doctor_department = res.data.userInfo.userDescription || '';
        }).catch(() => {
            this.md_userType = 1;
            this.md_userTypeText = '医生';
        });
    },
    
    deleteRow(index) {
        this.text_table.splice(index, 1);
    },
    
    addRow() {
        if (this.md_input == '') return;
        this.text_table.push({text: this.md_input});
        this.md_input = '';
    },
    
    handleFileChange() {
        const picker = this.$refs.md_imgShow;
        const file = picker.files[0];
        this.imageReading = false;
        this.md_img_base64String = '';
        this.md_el_avatar_01_src = '/images/null_avatar.jpg';
        if (!file) return;
        if (file.size > 12 * 1024 * 1024) {
            picker.value = '';
            this.$message.warning('图片不能超过 12 MiB');
            return;
        }
        const reader = new FileReader();
        this.imageReading = true;
        reader.onload = () => {
            if (picker.files[0] !== file) return;
            this.md_img_base64String = reader.result;
            this.md_el_avatar_01_src = reader.result;
            this.imageReading = false;
        };
        reader.onerror = () => {
            if (picker.files[0] !== file) return;
            this.imageReading = false;
            picker.value = '';
            this.$message.error('图片读取失败，请重新选择');
        };
        reader.readAsDataURL(file);
    },
    
    getResult() {
        if (this.md_analyzing || this.imageReading || this.pendingMode) return;
        if (this.text_table.length === 0 && !this.md_img_base64String) {
            this.$message.warning('请填写主诉或上传胸片');
            return;
        }
        
        this.md_analyzing = true;
        var text_arr = this.text_table.map(item => item.text);
        
        const requestData = {
            language: this.md_text_language,
            texts: text_arr,
            imageBase64: this.md_img_base64String,
            patient_name: this.md_patient_name || '待填写',
            patient_sex: this.md_patient_sex || '待填写',
            patient_age: this.md_patient_age || '待填写'
        };
        
        multimodalDiagnosisSubmitTask(requestData).then((res) => {
            if (res.data.code != 0) {
                errHandle("诊断失败：" + res.data.msg);
                this.md_analyzing = false;
                return;
            }
            
            const data = res.data.data;
            
            this.submittedImage = data.report_data?.image_preview || requestData.imageBase64;
            this.evidence = data.evidence || [];
            this.evidenceWarning = data.evidence_warning || '';
            this.localElapsed = data.elapsed_ms || 0;
            this.cloudAvailable = data.cloud_available === true;
            this.stopReviewStream();
            this.reviewResult = null;
            this.reviewMode = '';
            this.savedReviews = {};
            
            // 保存完整报告数据
            if (data.report_data) {
                this.md_reportData = data.report_data;
                this.evidenceReport = data.report_data;
                this.linkPatientId = '';
                this.linkConfirmed = false;
                this.linkedRecord = null;
                this.canAssociate = true;
            }
            
            // 显示弹窗
            this.md_resultFormVisible = true;
            this.md_analyzing = false;
            
        }).catch((err) => {
            this.md_analyzing = false;
            errHandle("请求失败：" + err.message);
        });
    },  

    viewFullReport() {
        this.md_fullReportVisible = true;
    },
    
    async exportPDF(reportId = this.md_reportData.report_id) {
        if (!reportId) {
            this.$message.warning('没有可导出的报告');
            return;
        }
        
        try {
            await exportReportPDF(reportId);
            this.$message.success('PDF导出成功');
        } catch (error) {
            this.$message.error('PDF导出失败');
        }
    },
    async requestEvidenceReview(mode) {
        if (this.pendingMode || !this.cloudAvailable || !this.evidenceReport?.report_id) return;
        const reportId = this.evidenceReport.report_id;
        this.pendingMode = mode;
        this.reviewStage = '';
        this.reviewReconnectMode = '';
        try {
            const {data} = await queueDiagnosisReview(reportId, mode);
            if (this.evidenceReport.report_id !== reportId) return;
            this.applyReviewState(mode, data.data);
            if (data.data.status === 'running') this.watchReview(reportId, mode);
        } catch (err) {
            if (this.evidenceReport?.report_id !== reportId) return;
            this.pendingMode = '';
            this.$message.error(err.response?.data?.detail || '云端暂不可用，已保留本地证据');
        }
    },
    applyReviewState(mode, state) {
        const running = state.status === 'running';
        this.pendingMode = running ? mode : '';
        this.reviewStage = state.stage || '';
        if (!running) {
            this.reviewResult = state.result || {status: state.status, results: []};
            this.reviewMode = mode;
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
                if (!controller.signal.aborted) this.applyReviewState(mode, state);
            });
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
            this.linkPatientId = '';
            this.linkConfirmed = false;
            this.linkedRecord = snapshot.linked_record;
            this.canAssociate = snapshot.can_associate;
            this.submittedImage = snapshot.report_data.image_preview || '';
            this.evidence = snapshot.evidence;
            this.evidenceWarning = snapshot.evidence_warning;
            this.localElapsed = snapshot.elapsed_ms;
            this.cloudAvailable = snapshot.cloud_available;
            this.reviewResult = snapshot.review;
            this.savedReviews = snapshot.reviews;
            this.reviewMode = snapshot.reviews.deep ? 'deep' : snapshot.reviews.quick ? 'quick' : '';
            this.reportHistoryVisible = false;
            this.md_resultFormVisible = true;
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
        }
    },
    viewSavedReview(mode) {
        this.reviewMode = mode;
        this.reviewResult = this.savedReviews[mode];
    },
    async suggestPatients(query, showSuggestions) {
        const text = query.trim();
        if (text.length < 2) {
            showSuggestions([]);
            return;
        }
        try {
            const {data} = await searchKnownPatients(text);
            if (this.linkPatientId.trim() !== text) return;
            showSuggestions(data.data.map(patient => ({...patient, value: patient.patient_id})));
        } catch {
            showSuggestions([]);
        }
    },
    async linkReport() {
        if (!this.linkPatientId.trim() || !this.linkConfirmed || this.linkSaving) return;
        this.linkSaving = true;
        try {
            const {data} = await associateDiagnosisReport(this.md_reportData.report_id, this.linkPatientId.trim());
            if (data.code !== 0) throw new Error(data.msg);
            this.linkedRecord = {medrec_id: data.medrecId};
            this.$message.success(data.msg);
        } catch (err) {
            this.$message.error(err.response?.data?.detail || err.message || '关联失败');
        } finally {
            this.linkSaving = false;
        }
    }
},  
mounted() {
    this.md_pageLoad();
},
beforeUnmount() {
    this.stopReviewStream();
}
    

};

</script>
<template>
  <div class="common-layout" id="MultimodalDiagnosis-common-layout">
    <el-container style="height: 100%;">
      <el-container style="height: 100%;">
        <el-header id="MultimodalDiagnosis-elHeader">
          <div id="MultimodalDiagnosis-elHeader-title01">
            <div id="MultimodalDiagnosis-elHeader-title03">
              <nobr>智能多模态辅助诊疗系统</nobr>
            </div>
            <div id="MultimodalDiagnosis-elHeader-title02">
              <nobr>基于双向视觉文本对齐的辅助诊疗工作流</nobr><br>
              <span id="MultimodalDiagnosis-elHeader-title04">
                <nobr>Multimodal Intelligent Auxiliary Diagnosis Based on Deep Learning</nobr>
              </span>
            </div>
          </div>
        </el-header>
        <el-main>
          <div style="display: flex; flex-direction: column; height: 100%;">
            <div style="font-family: HPHS;">
              <el-card shadow="always" style="width: 100%; box-shadow: 0 0.35rem 0.35rem 0 rgba(0,0,0,0.5);"> 
                <div id="MultimodalDiagnosis-Label01">
                  <div style="padding-bottom: 0.2rem;">
                    <el-icon><Star /></el-icon>
                    使用方法：请选择胸部 X 光片（JPG、PNG、WebP 或 BMP）。
                    可补充主诉，系统将展示影像分析及症状规则匹配结果，供人工复核。
                    <b>注意，概率值大不代表对应描述一定正确，仅代表该描述与其他描述相比之下相对正确的概率。</b>
                  </div>
                  <div style="padding-bottom: 0.3rem;">
                    <el-icon><Star /></el-icon>
                    可以补充中文主诉，系统将提取匹配词供复核。
                  </div>
                  <div style="padding-bottom: 0.3rem;" v-if="md_userType == 1">
                    <el-icon><Star /></el-icon>
                    您的身份为<b>医师</b>，可结合您的专业知识使用此功能，结果由AI推断，仅供参考。
                  </div>
                  <div style="padding-bottom: 0.3rem;" v-else>
                    <el-icon><Star /></el-icon>
                    您的身份为<b>{{ md_userTypeText }}</b>，建议您在专业医师的指导下使用该功能。其结果由AI推断，仅供参考。
                  </div>
                </div>
              </el-card>
              <br />
            </div>
            <div style="flex: 1; display: flex;" v-loading="md_analyzing" element-loading-text="正在分析，请稍候" element-loading-background="rgba(0, 0, 0, 0.75)">
              <div style="width: 100%; height: 100%;">
                <el-card style="max-height: 100%; height: 100%;">
                  <div style="color: darkblue; font-weight: bold; display: flex; align-items: center;">
                    <el-icon><Document /></el-icon><span>待分析的诊断内容表</span>
                  </div>
                  <el-scrollbar height="calc(99vh - 21rem)">
                    <el-table :data="text_table">
                      <el-table-column type="index" label="序号" width="60%" />
                      <el-table-column prop="text" label="待分析的诊断内容" />
                      <el-table-column prop="operation" label="操作" width="75%">
                        <template #default="scope">
                          <el-button link type="primary" size="small" @click.prevent="deleteRow(scope.$index)">
                            删除
                          </el-button>
                        </template>
                      </el-table-column>
                    </el-table>
                  </el-scrollbar>
                </el-card>
              </div>



              <div style="width: 100%; background-color: rgb(200,200,200); padding: 1rem; margin-left: 1rem; border-radius: 10px;">
                


                <div style="display: flex; gap: 15px; flex-wrap: wrap; margin-bottom: 10px; padding: 8px 12px; background: white; border-radius: 8px;">
        <div>
            <label style="font-size: 13px; font-weight: bold;">患者姓名</label>
            <el-input v-model="md_patient_name" placeholder="请输入姓名" style="width: 110px;" size="small" />
        </div>
        <div>
            <label style="font-size: 13px; font-weight: bold;">性别</label>
            <el-select v-model="md_patient_sex" placeholder="请选择" style="width: 80px;" size="small">
                <el-option label="男" value="男" />
                <el-option label="女" value="女" />
            </el-select>
        </div>
        <div>
            <label style="font-size: 13px; font-weight: bold;">年龄</label>
            <el-input v-model="md_patient_age" placeholder="请输入年龄" style="width: 70px;" size="small" />
        </div>
    </div>

                <div style="color: darkblue; font-weight: bold; display: flex; align-items: center;">  
                  <el-icon><Setting /></el-icon><span>待分析诊断内容设置</span>
                </div>
                <div style="margin-left: 1rem;">
                  <div style="font-family: HPHS; margin: 0.5rem;">
                    添加待分析的诊断内容
                  </div>
                  <div style="width: 100%;">
                    <el-input v-model="md_input" placeholder="请您输入" style="width: 60%;" />&nbsp;
                    <el-button type="primary" @click="addRow()">添加</el-button>
                  </div>
                </div>
                <div style="margin-left: 1rem;">
                  <div style="font-family: HPHS; margin: 0.5rem;">
                    语言类型：
                    <el-radio-group v-model="md_text_language">
                      <el-radio value="zh">中文</el-radio>
                      <el-radio value="en">英文</el-radio>
                    </el-radio-group>
                  </div>
                </div>
                <div style="display: flex;">
                  <div style="margin-left: 1rem;">
                    <div style="font-family: HPHS; margin: 0.5rem;">
                      请选择胸部 X 光片
                    </div>
                    <div style="width: 100%;">
                      <input type="file" class="file-input" id="imgSelect" @change="handleFileChange()" ref="md_imgShow" aria-label="上传胸片" accept=".jpg,.jpeg,.png,.webp,.bmp" />
                      <div style="margin-top: 2rem; text-align: center;">
                        <div style="width: 100%;" class="colorful-div">
                          <el-button type="primary" size="large" :loading="md_analyzing" :disabled="imageReading || !!pendingMode" @click="getResult()" style="width: 100%;">
                            <el-icon><Promotion /></el-icon>&nbsp;
                            <b>一键分析</b>
                          </el-button>
                        </div>
                      </div>
                    </div>
                  </div>
                  <div style="margin-left: 3rem; display: flex; align-items: center;">
                    <el-image :src="md_el_avatar_01_src" id="md-el-avatar-01" ref="md_el_avatar_01" style="border-radius: 4px; max-height: 8.5rem; max-width: 8.5rem; background-size: cover; box-shadow: 0 0.35rem 0.35rem 0 rgba(0,0,0,0.5); object-fit: cover;" :preview-src-list="[md_el_avatar_01_src]">
                    </el-image>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </el-main>
      </el-container>
    </el-container>

    <el-button class="screening-history" plain @click="openReportHistory">历史报告</el-button>
    <el-dialog v-model="reportHistoryVisible" title="历史报告" width="min(920px, 96vw)">
      <form class="history-filters" @submit.prevent="loadReportHistory()">
        <el-input v-model="reportHistoryQuery" clearable maxlength="100" aria-label="搜索报告" placeholder="患者姓名或报告编号" :disabled="reportHistoryLoading" @clear="loadReportHistory()" />
        <el-select v-model="reportHistoryState" aria-label="关联状态" :disabled="reportHistoryLoading" @change="loadReportHistory()">
          <el-option label="全部状态" value="all" />
          <el-option label="待关联" value="pending" />
          <el-option label="已关联" value="linked" />
        </el-select>
        <el-button native-type="submit" :loading="reportHistoryLoading">搜索</el-button>
      </form>
      <el-table :data="reportHistory" v-loading="reportHistoryLoading" empty-text="暂无报告">
        <el-table-column prop="created_at" label="时间" min-width="145" />
        <el-table-column prop="patient_name" label="姓名" min-width="90" />
        <el-table-column prop="final_diagnosis" label="筛查摘要" min-width="160" />
        <el-table-column label="病历状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.state === 'linked' ? 'success' : row.state === 'pending' ? 'warning' : 'info'">
              {{ {linked: '已关联', pending: '待关联', archive: '存档'}[row.state] }}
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
    <el-dialog v-model="md_resultFormVisible" title="筛查证据工作台" width="min(1020px, 95vw)">
      <EvidenceWorkbench
        v-if="md_resultFormVisible && evidenceReport"
        :key="evidenceReport.report_id"
        :evidence="evidence"
        :image="submittedImage"
        :image-info="evidenceReport.image_info"
        :heatmap="evidenceReport.heatmap_image"
        :complaint="evidenceReport.symptoms_text"
        :warning="evidenceWarning"
        :elapsed="localElapsed"
        :cloud-available="cloudAvailable"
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
        <el-button v-if="evidenceReport" type="primary" @click="viewFullReport">查看报告草稿</el-button>
      </template>
    </el-dialog>

<el-dialog v-model="md_fullReportVisible" title="诊断报告" width="85%" :close-on-click-modal="false">
    <div id="report-content" style="padding: 30px; background: white; font-family: '宋体', serif; max-height: 70vh; overflow-y: auto;">
        <!-- 报告头部 -->
        <div style="text-align: center; border-bottom: 2px solid #333; padding-bottom: 15px;">
            <h2 style="margin: 0;">智能多模态辅助诊疗系统 - 诊断报告</h2>
            <p style="color: #666; margin: 5px 0;">
                报告编号: {{ md_reportData.report_id }} | 
                生成时间: {{ md_reportData.created_at }}
            </p>
        </div>
        
        <!-- 患者信息 -->
        <div style="margin: 15px 0; display: flex; gap: 20px; flex-wrap: wrap; padding: 10px; background: #f8f9fa; border-radius: 6px;">
            <span><strong>患者姓名：</strong>{{ md_reportData.patient_name }}</span>
            <span><strong>性别：</strong>{{ md_reportData.patient_sex }}</span>
            <span><strong>年龄：</strong>{{ /^\d+$/.test(md_reportData.patient_age) ? md_reportData.patient_age + ' 岁' : md_reportData.patient_age || '待填写' }}</span>
        </div>
        
        <!-- 医生信息 -->
        <div style="margin: 15px 0; display: flex; gap: 20px; flex-wrap: wrap; padding: 10px; background: #e8f5e9; border-radius: 6px;">
            <span><strong>报告医生：</strong>{{ md_reportData.doctor_name }}</span>
            <span><strong>所属医院：</strong>{{ md_reportData.doctor_hospital || '未填写' }}</span>
            <span><strong>科室：</strong>{{ md_reportData.doctor_department || '未填写' }}</span>
            <span><strong>联系电话：</strong>{{ md_reportData.doctor_phone || '未填写' }}</span>
        </div>
        
        <!-- 1. 影像分析 -->
        <div style="margin: 15px 0; border: 1px solid #ddd; padding: 15px; border-radius: 6px;">
            <h4 style="margin-top: 0;">1. 影像分析结果</h4>
            <div style="display: flex; gap: 20px; flex-wrap: wrap;">
                <div style="flex: 1; min-width: 200px;">
                    <p><strong>影像类型：</strong>{{ md_reportData.image_type }}</p>
                    <p v-if="md_reportData.image_info" :title="md_reportData.image_info.sha256">
                        <strong>文件指纹：</strong>{{ md_reportData.image_info.sha256.slice(0,12) }}
                        · {{ md_reportData.image_info.width }} × {{ md_reportData.image_info.height }}
                    </p>
                    <p><strong>ResNet18 模型分数：</strong>{{ md_reportData.resnet_score ?? '未分析' }}</p>
                    <p><strong>病变位置：</strong>{{ md_reportData.lesion_location }}</p>
                    <p><strong>影像表现：</strong>{{ md_reportData.image_findings }}</p>
                </div>
                <div style="flex: 1; min-width: 200px; text-align: center;" v-if="md_reportData.image_preview || md_reportData.heatmap_image">
                    <el-image :src="md_reportData.image_preview || md_reportData.heatmap_image" style="max-height: 320px; max-width: 100%; border: 1px solid #ddd; border-radius: 4px;" fit="contain"/>
                    <p style="font-size: 12px; color: #666;">{{ md_reportData.image_preview ? '实际上传影像的本地预览' : '定位区域图' }}</p>
                    <el-image v-if="md_reportData.image_preview && md_reportData.heatmap_image" :src="md_reportData.heatmap_image" style="max-height: 320px; max-width: 100%;" fit="contain"/>
                    <p v-if="md_reportData.image_preview && md_reportData.heatmap_image">YOLO 待复核区域</p>
                </div>
            </div>
        </div>
        
        <!-- 2. 症状解析 -->
        <div style="margin: 15px 0; border: 1px solid #ddd; padding: 15px; border-radius: 6px;">
            <h4 style="margin-top: 0;">2. 症状描述解析</h4>
            <p><strong>主诉：</strong>{{ md_reportData.symptoms_text }}</p>
            <p><strong>提取症状：</strong>{{ md_reportData.extracted_symptoms }}</p>
        </div>
        
        <!-- 3. 诊断结论 -->
        <div style="margin: 15px 0; border: 1px solid #ddd; padding: 15px; border-radius: 6px; background: #f0f7ff;">
            <h4 style="margin-top: 0;">3. 诊断结论</h4>
            <p><strong>初步诊断：</strong>{{ md_reportData.initial_diagnosis }}</p>
            <p><strong>本地摘要：</strong>{{ md_reportData.final_diagnosis }}</p>
            <p><strong>严重程度：</strong>
                <el-tag :type="md_reportData.severity === 'HIGH' ? 'danger' : md_reportData.severity === 'MEDIUM' ? 'warning' : 'info'">
                    {{ md_reportData.severity_display || md_reportData.severity }}
                </el-tag>
            </p>
            <p><strong>诊断依据：</strong>{{ md_reportData.reasoning }}</p>
        </div>
        
        <!-- 4. 处理建议 -->
        <div style="margin: 15px 0; border: 1px solid #ddd; padding: 15px; border-radius: 6px;">
            <h4 style="margin-top: 0;">4. 处理建议</h4>
            <ul style="padding-left: 20px;">
                <li v-for="(item, index) in md_reportData.advice_list" :key="index">{{ item }}</li>
            </ul>
        </div>
        
        <section class="record-link" aria-label="关联病历">
            <h4>人工复核后关联病历</h4>
            <p v-if="linkedRecord">
                <router-link :to="{name: 'MedicalRecordInner', query: {medrecId: linkedRecord.medrec_id}}">打开已关联病历</router-link>
            </p>
            <template v-else-if="canAssociate">
                <el-autocomplete v-model="linkPatientId" aria-label="患者姓名或账号编号"
                  placeholder="搜索已有病历的患者，或输入账号编号"
                  :fetch-suggestions="suggestPatients" :trigger-on-focus="false" clearable maxlength="100"
                  @update:model-value="linkConfirmed = false">
                    <template #default="{ item }">
                        <strong>{{ item.patient_name }}</strong> <small>{{ item.patient_id }}</small>
                    </template>
                </el-autocomplete>
                <el-checkbox v-model="linkConfirmed">已复核报告并核对患者身份</el-checkbox>
                <el-button :loading="linkSaving" :disabled="!linkConfirmed || !linkPatientId.trim()" @click="linkReport">关联病历</el-button>
            </template>
            <p v-else>该报告为存档，可查看内容和导出 PDF。</p>
        </section>
        <!-- 签名 -->
        <div style="margin-top: 30px; text-align: right; border-top: 1px solid #ddd; padding-top: 15px;">
            <p>报告医生签名：______________ &nbsp;&nbsp; 日期：______________</p>
            <p style="font-size: 12px; color: #999;">* 本报告由AI辅助生成，仅供参考，请以临床医生判断为准</p>
        </div>
    </div>
    
    <template #footer>
        <el-button @click="md_fullReportVisible=false">关闭</el-button>
        <el-button type="primary" @click="exportPDF()">📥 导出PDF</el-button>
    </template>
</el-dialog>

  </div>
</template>
<style scoped>
.screening-history { margin: 1rem; }
.history-filters { display: grid; grid-template-columns: minmax(0, 1fr) 8rem auto; gap: .5rem; margin-bottom: .8rem; }
.history-pagination { margin-top: .8rem; }
.record-link { margin: 1rem 0; padding: 1rem; border: 1px solid #d8e4e8; border-radius: .5rem; }
@font-face 
{
  font-family: font01;
  src: url("/fonts/font01.woff");
}
@font-face {
  font-family: HPHS;
  src: url("/fonts/HPHS.woff");
}
@font-face
{
  font-family: ubuntu;
  src:url("/fonts/ubuntu.woff2");
}
@font-face {
  font-family: xinwei;
  src: url("/fonts/xinwei.woff");
}
#MultimodalDiagnosis-elHeader
{
  height: 5rem;
  color: white;
  background-image:linear-gradient(to right, rgb(0, 135, 255), rgb(0, 0, 108));
  box-shadow: 0 0.35rem 0.35rem 0 rgba(0,0,0,0.5);
  border-radius: 0 0 10px 10px;
}
#MultimodalDiagnosis-elHeader-title01
{
  font-family: xinwei ,serif;
  padding-top: 0.75rem;
  padding-left: 1.5rem;
  font-size: 2.7rem;
  display: flex;
}
#MultimodalDiagnosis-elHeader-title02
{
  font-family: HPHS,serif;
  font-size: 1.3rem;
  padding-top: 0.3rem;
  padding-left: 1.35rem;
  font-style: italic;
  color: rgb(180, 255, 255);
  text-shadow: 1px 1px black;
  flex-grow: 14;
}
#MultimodalDiagnosis-elHeader-title03
{
  flex-grow: 1;
  text-shadow: 2px 2px black;
  display: flex;
  align-items: center;
}
#MultimodalDiagnosis-elHeader-title04
{
  font-size: 0.9rem;
  font-family: ubuntu,serif;
  color: rgb(100, 255, 255);
  text-shadow: 1px 1px black;
}
#MultimodalDiagnosis-common-layout
{
  width:100%;
  height: 100%;
}
#MultimodalDiagnosis-Label01
{
  font-size: 0.8rem;
}
@media screen and (max-width:40rem)
{
  #MultimodalDiagnosis-elHeader
  {
    height: 5rem;
  }
  #MultimodalDiagnosis-elHeader-title01
  {
    padding-top: 0.4rem;
    font-size: 1.85rem;
    padding-left: 0;
    display: block;
  }
  #MultimodalDiagnosis-elHeader-title02
  {
    font-size: 1rem;
    padding-top: 0.2rem;
    text-align: center;
  }
  #MultimodalDiagnosis-elHeader-title03
  {
    text-align: center;
    display: block;
  }
  #MultimodalDiagnosis-elHeader-title04
  {
    display: none;
  }
}
</style>
