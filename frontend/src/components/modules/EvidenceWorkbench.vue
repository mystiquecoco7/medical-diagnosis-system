<script setup>
import { computed, nextTick, ref, watch } from 'vue';
import MultimodalAlignment from './MultimodalAlignment.vue';
import ScreeningProgress from './ScreeningProgress.vue';

const props = defineProps({
  evidence: { type: Array, required: true },
  alignment: { type: Array, default: () => [] },
  textSummary: { type: String, default: '' },
  modelVersions: { type: Object, default: () => ({}) },
  regionalFusion: { type: Object, default: null },
  localMedgemma: { type: Object, default: null },
  image: { type: String, default: '' },
  imageInfo: { type: Object, default: null },
  heatmap: { type: String, default: '' },
  candidateImage: { type: String, default: '' },
  attentionImage: { type: String, default: '' },
  complaint: { type: String, default: '' },
  patientHistory: { type: String, default: '' },
  warning: { type: String, default: '' },
  elapsed: { type: Number, default: null },
  cloudAvailable: Boolean,
  cloudConfigured: { type: Boolean, default: null },
  cloudAuthorized: { type: Boolean, default: null },
  publication: { type: Object, default: null },
  review: { type: Object, default: null },
  reviewMode: { type: String, default: '' },
  savedReviews: { type: Object, default: () => ({}) },
  pendingMode: { type: String, default: '' },
  reviewStage: { type: String, default: '' },
  reconnectMode: { type: String, default: '' },
});
const emit = defineEmits(['review', 'view-review', 'reconnect']);
const viewLayer = ref('');
const brightness = ref(100);
const contrast = ref(100);
const selected = ref('');
const cards = ref(null);
const layers = computed(() => [
  {id:'original',label:'原片',src:props.image,description:'上传的胸片'},
  {id:'yolo',label:'YOLO 定位',src:props.heatmap,description:'检测置信度达到 0.30 的区域，仍需人工核对。'},
  {id:'candidate',label:'低置信候选',src:props.candidateImage,description:'置信度 0.15–0.30 的候选区域，需人工确认。'},
  {id:'attention',label:'分类解释图',src:props.attentionImage,description:'Grad-CAM 显示 ResNet18 肺炎分类的粗略关注区域，供排查模型依据。若热区集中在腋下、片边或标记附近，请核对原片和 YOLO 定位。不代表准确病变位置或边界。'},
].filter(layer => layer.src));
const activeLayer = computed(() => layers.value.find(layer => layer.id === viewLayer.value));
const displayImage = computed(() => activeLayer.value?.src || '');
watch(layers, available => {
  if (!available.some(layer => layer.id === viewLayer.value)) {
    viewLayer.value = ['yolo','candidate','original','attention'].find(id => available.some(layer => layer.id === id)) || '';
  }
}, {immediate:true});
const selectedCard = computed(() => props.evidence.find(card => card.id === selected.value));
const selectedRegion = computed(() => {
  const region = selectedCard.value?.region;
  if (!region || !props.imageInfo?.width || !props.imageInfo?.height) return null;
  const expectedLayer = selected.value.startsWith('C') ? 'candidate' : 'yolo';
  return viewLayer.value === expectedLayer || viewLayer.value === 'original' ? region : null;
});
const regions = computed(() => props.evidence.filter(card => card.region));
const regionGroups = computed(() => {
  const counts = new Map();
  for (const card of regions.value) {
    const label = card.region.class_label || card.region.class_name || '定位区域';
    const group = counts.get(label) || {label, regular: 0, candidate: 0, first: card.id};
    if (card.id.startsWith('C')) group.candidate++;
    else { group.regular++; group.first = card.id; }
    counts.set(label, group);
  }
  return [...counts.values()];
});
const modes = [ {id: 'quick', label: '快速摘要'}, {id: 'deep', label: '三角色会诊'} ];
const cloudNotice = computed(() => {
  if (props.cloudConfigured === false) return '云端未配置，当前可直接查看本地分析。';
  if (props.cloudAuthorized === false) return '当前医师无权限对这份报告发起会诊。';
  return props.evidence.length ? '云端未配置或本次不可用，可继续查看本地分析。' : '存档报告可查看和导出。';
});
const modeLabel = computed(() => modes.find(item => item.id === props.reviewMode)?.label || '云端分析');
const hasMedgemmaEvidence = computed(() => props.evidence.some(card => card.id === 'MG1'));
const screening = computed(() => props.evidence.find(card => card.id === 'S1'));
const officialFindings = computed(() => props.alignment.filter(row =>
  row.official_count > 0
).map(row => row.label));
const highestConsistentScore = computed(() => (props.regionalFusion?.scores || [])
  .filter(item => officialFindings.value.includes(item.label))
  .reduce((highest, finding) => !highest || finding.score > highest.score ? finding : highest, null));
const coverage = computed(() => props.regionalFusion?.coverage);
const experiment = computed(() => props.regionalFusion?.effusion_experiment);
const cueNames = { chest_pain: '胸痛', dyspnea: '呼吸困难或气短' };
const findingKeys = { PleuralEffusion: ['Effusion'], NoduleMass: ['Nodule', 'Mass'] };
const reviewTerms = computed(() => (coverage.value?.review_only || [])
  .map(item => item.term + '（' + item.reason + '）').join('、'));

function medgemmaFindingStatus(label) {
  const card = props.evidence.find(card => card.id === 'MG1');
  if (Array.isArray(card?.findings)) {
    const labels = {mentioned: '提示', negated: '描述未见', uncertain: '不确定'};
    return [...new Set(card.findings.filter(item => item.label === label)
      .map(item => labels[item.status]).filter(Boolean))].join(' / ') || '未提取';
  }
  const descriptions = card?.value;
  const matching = String(descriptions || '').split('；')
    .map(item => item.replace(/^(左侧|右侧|双侧)/, ''))
    .filter(item => item.startsWith(label + '（'));
  const states = ['提示', '描述未见', '不确定']
    .filter(state => matching.includes(label + '（' + state + '）'));
  return states.join(' / ') || '未提取';
}

const sourceMatrix = computed(() => {
  const scores = props.regionalFusion?.scores || [];
  if (!scores.length) return [];
  return scores.map(item => {
    const keys = [item.class, ...(findingKeys[item.class] || [])];
    const matches = props.alignment.filter(row => keys.includes(row.class_name) || row.label === item.label);
    const total = key => matches.reduce((n, row) => n + (row[key] || 0), 0);
    const findings = [
      [total('official_count'), '正式'],
      [total('tentative_count') || Math.max(0, total('regular_count') - total('official_count')), '待复核'],
      [total('candidate_count'), '低置信候选'],
    ].filter(([count]) => count > 0);
    const review = new Set(matches.flatMap(row => [
      ...(row.context_terms || []), ...(row.qualified_context || []),
      ...(row.text_status && row.text_status !== '未明确提及' ? [row.text_status] : []),
    ]));
    const scored = item.scoring_terms?.join('、');
    for (const term of item.scoring_terms || []) review.delete(term);
    const text = [scored && scored + '（评分）', review.size && [...review].join('、') + '（核对）']
      .filter(Boolean).join(' / ');
    return {
      ...item, imageOn: !!findings.length,
      image: findings.map(([count, label]) => label + ' ' + count + ' 处').join(' / ') || '暂无对应定位',
      textOn: !!scored || Math.abs(item.complaint_delta || 0) > 1e-6,
      text: text || (item.complaint_delta ? '已有修正' : '—'),
      mgState: medgemmaFindingStatus(item.label),
    };
  });
});
// N1/N2 双向交叉注意力对齐：词 × ROI 热格，展示模型内部「词→区域」对齐偏向
const mg1Enabled = computed(() => props.localMedgemma?.status === 'completed' || hasMedgemmaEvidence.value);
const attentionData = computed(() => props.regionalFusion?.attention || null);
const ablationData = computed(() => props.regionalFusion?.ablation || null);
// #6 第7框（双向交叉注意力）增益对照：仅影像 / 无交叉注意力 / 完整融合三组真实前向
const fusionGain = computed(() => props.regionalFusion?.fusion_gain || null);
const attentionMax = computed(() => {
  const attn = attentionData.value;
  if (!attn?.word_to_region?.length) return 0;
  return Math.max(...attn.word_to_region.flat(), 0.0001);
});
const attentionSentence = computed(() => {
  const peak = attentionData.value?.peak;
  if (!peak) return '';
  const pct = (peak.weight * 100).toFixed(0);
  return `第 ${peak.region} 号${peak.region_label}框对「${peak.word}」的注意力权重约为 ${pct}%。`;
});
function attentionHeat(weight) {
  const ratio = attentionMax.value ? weight / attentionMax.value : 0;
  return { background: `rgba(26, 106, 129, ${(0.08 + ratio * 0.82).toFixed(3)})`, color: ratio > 0.55 ? '#fff' : '#173541' };
}
// N2/#8：按 ROI 原始像素坐标从原图裁出缩略图（纯 CSS，无额外请求）
function regionCropStyle(region) {
  const img = props.image;
  const w = props.imageInfo?.width;
  const h = props.imageInfo?.height;
  const b = region?.box;
  if (!img || !w || !h || !b) return {};
  const boxW = Math.max(1, b.x2 - b.x1);
  const boxH = Math.max(1, b.y2 - b.y1);
  const size = 44;
  const scale = (size / Math.max(boxW, boxH)) * 1.15;
  const posX = -(b.x1 * scale - (size - boxW * scale) / 2);
  const posY = -(b.y1 * scale - (size - boxH * scale) / 2);
  return {
    backgroundImage: `url("${img}")`,
    backgroundSize: `${(w * scale).toFixed(1)}px ${(h * scale).toFixed(1)}px`,
    backgroundPosition: `${posX.toFixed(1)}px ${posY.toFixed(1)}px`,
    backgroundRepeat: 'no-repeat',
  };
}
// 悬停热格/列头时联动选中对应证据卡并切到 YOLO 图层（不滚动，避免抖动）
function previewRegion(region) {
  const card = props.evidence.find(card => card.region &&
    ['x1', 'y1', 'x2', 'y2'].every(k => Math.abs(Number(card.region[k] || 0) - Number(region?.box?.[k] || 0)) < 2));
  if (card) selectCard(card.id);
}
function needsUpdatedDraft(mode) {
  const saved = props.savedReviews[mode];
  return props.cloudAvailable && saved && ((hasMedgemmaEvidence.value && !saved.medgemma_included) ||
    (saved.patient_draft_version || 0) < 2);
}
const canView = mode => props.savedReviews[mode] && !needsUpdatedDraft(mode);
const canStart = mode => !props.pendingMode && (canView(mode) || (!props.reconnectMode && props.cloudAvailable));
function modeButtonLabel(mode) {
  if (needsUpdatedDraft(mode.id)) return '重新生成' + mode.label;
  if (props.savedReviews[mode.id]) return '查看' + mode.label;
  if (props.reviewMode === mode.id && ['partial','unavailable','interrupted'].includes(props.review?.status)) return '重试' + mode.label;
  return (mode.id === 'deep' ? '启动' : '生成') + mode.label;
}
function selectMode(mode) {
  if (!canStart(mode)) return;
  emit(canView(mode) ? 'view-review' : 'review', mode);
}
function referenceLabel(id) {
  const source = props.evidence.find(card => card.id === id);
  return source ? `${id} ${source.title}` : id;
}
const quoteParts = computed(() => {
  const span = selectedCard.value?.span;
  if (!span) return null;
  const text = Array.from(selectedCard.value?.source === 'history' ? props.patientHistory : props.complaint);
  return [text.slice(0, span[0]).join(''), text.slice(...span).join(''), text.slice(span[1]).join('')];
});
const reviewState = {
  completed: '分析已完成', partial: '部分结果已保留，可重试', unavailable: '云端暂未返回结果，可重试',
  not_configured: '未配置云端', skipped: '因其他角色未返回，暂未生成汇总',
  interrupted: '复核任务已中断，可重新提交',
};
const progressLabel = {
  queue: '正在启动云端会诊',
  summary: '正在生成快速摘要',
  specialists: '正在并行复核影像与主诉',
  synthesis: '正在综合证据并拟定诊疗建议',
  save: '正在保存会诊结果',
};
const reviewSteps = computed(() => props.pendingMode === 'deep' ?
  [['specialists', '影像与主诉复核'], ['synthesis', '跨模态证据汇总'], ['save', '会诊草稿保存']] :
  [['summary', '生成快速摘要'], ['save', '保存摘要']]);
const reviewProgressIndex = computed(() => reviewSteps.value.findIndex(step => step[0] === props.reviewStage));
const medgemmaStatus = { skipped: '本次未启用', unavailable: '本机未配置复核权重或运行程序', busy: '本机已有复核任务', timeout: '本地复核超时', failed: '本地复核未取得结果' };

async function highlight(id) {
  selectCard(id);
  await nextTick();
  const card = cards.value?.querySelector('[aria-pressed="true"]');
  card?.focus({ preventScroll: true });
  card?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
}
function selectCard(id) {
  selected.value = id;
  const layer = id === 'IA' ? 'attention' : /^C\d+/.test(id) ? 'candidate' : id === 'I2' || /^I[3-9]/.test(id) || /^I\d{2}/.test(id) ? 'yolo' : '';
  if (layers.value.some(item => item.id === layer)) viewLayer.value = layer;
}
</script>

<template>
  <section class="workbench" aria-label="筛查证据工作台">
    <div class="workbench-head">
      <div><h3>多模态证据复核</h3><p>{{ imageInfo ? '选择异常类别或证据卡，可定位对应区域、对照原片。' : '本次为主诉分析，未执行胸片推理。' }} 点击文本卡可核对主诉原文。</p></div>
      <span v-if="elapsed !== null" class="metric">本地分析 {{ elapsed }} ms</span>
    </div>
    <p class="report-status" role="status">{{ publication ? `正式报告已发布 · 第 ${publication.version} 版` : '当前为 AI 筛查草稿 · 请由医生填写结论并发布正式报告' }}</p>
    <p v-if="screening" class="notice" role="status">{{ screening.value }}</p>
    <p v-if="warning" class="notice" role="status">{{ warning }}</p>
    <section v-if="regionalFusion && regionalFusion.status !== 'skipped'" class="fusion-panel" aria-label="自研多模态融合结果">
      <h3>九类异常评分</h3>
      <template v-if="regionalFusion.status === 'completed'">
        <dl class="fusion-inputs">
          <div><dt title="ResNet18 整图 7×7 特征网格，共 49 个图像 token">全局网格 <span class="hint" aria-label="ResNet18 整图 7×7 特征网格">?</span></dt><dd>49</dd></div>
          <div><dt>ROI 区域</dt><dd>{{ regionalFusion.roi_count }}</dd></div>
          <div><dt>进入评分的主诉词</dt><dd>{{ regionalFusion.complaint_tokens }}</dd></div>
        </dl>
        <p v-if="!regionalFusion.roi_count || !regionalFusion.complaint_tokens">
          {{ !regionalFusion.roi_count ? '无可用定位框，使用整图特征。' : '' }}
          {{ !regionalFusion.complaint_tokens ? '本次分数由影像支路给出。' : '' }}
        </p>
        <p v-if="coverage && !coverage.verified" class="notice">无法核实训练覆盖信息，已采用影像基线。</p>
        <p v-if="coverage?.scoring_terms?.length" class="score-guide">参与评分的主诉词为 {{ coverage.scoring_terms.join('、') }}。</p>
        <p v-if="reviewTerms" class="score-guide">仅供复核的线索有 {{ reviewTerms }}。</p>
        <p v-if="regionalFusion.complaint_tokens && regionalFusion.text_used === false" class="score-guide">主诉已编码，本次展示分数保持影像基线。</p>
        <p class="score-guide" v-if="regionalFusion.scores.some(finding => finding.image_score != null)"><i aria-hidden="true" /> 刻线为影像基线，蓝色条为试验性融合参考分。九类评分没有正常类别。</p>
        <details v-if="regionalFusion.scores.some(finding => finding.image_score != null)" class="score-guide delta-rule">
          <summary>查看主诉修正规则</summary>
          <p v-if="coverage">当前版本按症状和类别核对训练记录。明确阳性、阴性各至少 {{ coverage.minimum_per_label }} 例的组合可参与试验性评分。否认、既往和待确认的线索保留供医生复核。</p>
          <p>有对应 ROI 时最多修正 ±0.08，其余最多 ±0.03。缺少可用主诉时采用影像基线。</p>
        </details>
        <p v-else class="score-guide">分数供医师复核。</p>
        <p v-if="highestConsistentScore" class="score-guide">
          与 YOLO 正式定位对应的最高融合参考分为 <strong>{{ highestConsistentScore.label }} {{ highestConsistentScore.score.toFixed(3) }}</strong>。
        </p>
        <p v-else class="score-guide">本次没有可对应的 YOLO 正式定位。请结合原片、候选区域与主诉核对。</p>
        <ul class="fusion-scores">
          <li v-for="finding in regionalFusion.scores" :key="finding.class">
            <strong>{{ finding.label }}</strong><span class="final-score">{{ finding.score.toFixed(3) }}</span>
            <div class="score-track" aria-hidden="true">
              <i :style="{ width: `${finding.score * 100}%` }" />
              <i v-if="finding.image_score != null" class="score-baseline" :style="{ left: `${finding.image_score * 100}%` }" />
            </div>
            <div v-if="finding.image_score != null" class="score-breakdown">
              <small>影像基线 {{ finding.image_score.toFixed(3) }}</small>
              <small>主诉修正 <b>{{ finding.complaint_delta >= 0 ? '+' : '' }}{{ finding.complaint_delta.toFixed(3) }}</b></small>
            </div>
          </li>
        </ul>
        <section v-if="experiment?.status === 'completed'" class="effusion-compare" aria-label="胸腔积液主诉修正实验">
          <header><strong>胸腔积液 · 主诉修正实验</strong><span>独立对照</span></header>
          <p>{{ experiment.cues.length ? '参与修正的主诉为' + experiment.cues.map(key => cueNames[key]).join('、') + '。' : '未提取到明确的胸痛或呼吸困难，本次沿用实验影像基线。' }}
            {{ experiment.localized ? '有胸腔积液定位框' : '无胸腔积液定位框' }}，修正上限 ±{{ experiment.limit }}。</p>
          <div class="comparison-values">
            <div>冻结影像基线<b>{{ experiment.image_score.toFixed(5) }}</b></div>
            <div>主诉修正<b>{{ experiment.delta > 0 ? '+' : '' }}{{ experiment.delta.toFixed(5) }}</b></div>
            <div>实验分数<b>{{ experiment.score.toFixed(5) }}</b></div>
          </div>
          <p>该实验使用独立的影像模型，仅供比较主诉的影响。结果不参与上方九类评分、云端会诊和正式报告。</p>
        </section>
        <p v-else-if="experiment?.status === 'unavailable'" class="score-guide">胸腔积液实验对照暂不可用，九类评分已保留。</p>
        <div v-if="sourceMatrix.length" class="source-matrix" role="table" aria-label="九类三源对照矩阵">
          <div class="matrix-head" role="row"><span role="columnheader">类别</span><span role="columnheader">影像</span><span role="columnheader">主诉</span><span role="columnheader">MedGemma{{ mg1Enabled ? '' : '（未启用）' }}</span><span role="columnheader">融合分</span></div>
          <div v-for="row in sourceMatrix" :key="row.class" class="matrix-row" role="row">
            <span role="cell"><strong>{{ row.label }}</strong></span>
            <span role="cell"><span class="signal" :class="{on:row.imageOn}" :title="row.image">{{ row.imageOn ? '●' : '○' }}</span> {{ row.image }}</span>
            <span role="cell"><span class="signal" :class="{on:row.textOn}">{{ row.textOn ? '●' : '○' }}</span> {{ row.text }}</span>
            <span role="cell">{{ row.mgState }}</span>
            <span role="cell">{{ row.score.toFixed(3) }} <small v-if="row.image_score != null">({{ row.complaint_delta >= 0 ? '+' : '' }}{{ row.complaint_delta.toFixed(3) }})</small></span>
          </div>
          <p class="score-guide">“评分”表示用于该类参考分，“核对”表示保留相关主诉供医生查看。</p>
        </div>
        <details v-if="attentionData" open class="attention-alignment">
          <summary><strong>双向交叉注意力对齐</strong><span v-if="attentionSentence" class="attention-takeaway"> · {{ attentionSentence }}</span></summary>
          <p class="score-guide">下表为「主诉词 → ROI 框」的多头平均注意力权重（颜色越深权重越高），另附每个框最关注的 3 个词。权重在 57 个 token（49 个整图网格 + 最多 8 个 ROI）上 softmax，此表只列出 ROI 列，故行和通常小于 100%。仅反映模型内部对齐偏向，不等于因果贡献或病灶定位依据，需医师结合原片核对。</p>
          <div class="attention-matrix" role="table" aria-label="主诉词与定位框注意力热格">
            <div class="attention-row attention-head" role="row">
              <span role="columnheader">主诉词</span>
              <span v-for="region in attentionData.regions" :key="region.index" role="columnheader"
                    class="attention-col" :title="`${region.label} · 置信 ${(region.confidence * 100).toFixed(1)}% · 悬停定位原片`" @mouseenter="previewRegion(region)">
                <span class="attention-crop" :style="regionCropStyle(region)"></span>
                <span>第 {{ region.index }} 号 {{ region.label }}</span>
              </span>
            </div>
            <div v-for="(word, wi) in attentionData.words" :key="wi" class="attention-row" :class="{ 'attention-negated': word.status === 'negated' }" role="row">
              <span role="cell">{{ word.text || word.label }}</span>
              <span v-for="(weight, ri) in attentionData.word_to_region[wi]" :key="ri" role="cell"
                    class="attention-cell" :style="attentionHeat(weight)" @mouseenter="previewRegion(attentionData.regions[ri])"
                    :title="`${word.text || word.label} → 第 ${attentionData.regions[ri].index} 号${attentionData.regions[ri].label}：${(weight * 100).toFixed(1)}% · 悬停定位原片`">{{ (weight * 100).toFixed(0) }}%</span>
            </div>
          </div>
          <p v-if="!coverage" class="score-guide">灰色行表示主诉「否认」的表述（如「无咯血」），模型仍会为其分配对齐权重以理解否定语义，不代表影像支持该异常，请以影像与医师复核为准。</p>
          <ul class="attention-top">
            <li v-for="item in attentionData.region_top_words" :key="item.region">
              <strong>第 {{ item.region }} 号 {{ item.label }}</strong>：
              <span v-for="(w, i) in item.top_words" :key="i">{{ w.word }} {{ (w.weight * 100).toFixed(0) }}%<template v-if="i < item.top_words.length - 1">、</template></span>
            </li>
          </ul>
          <div v-if="fusionGain" class="fusion-gain-block">
            <strong>双向交叉注意力分差对照</strong>
            <p class="score-guide">{{ fusionGain.note }}</p>
            <div class="attention-matrix" role="table" aria-label="关闭双向交叉注意力前后九类融合分对照">
              <div class="attention-row attention-head" role="row">
                <span role="columnheader">类别</span>
                <span role="columnheader">仅影像</span>
                <span role="columnheader">无交叉注意力</span>
                <span role="columnheader">完整融合</span>
                <span role="columnheader">原始分差</span>
                <span role="columnheader">修正后分差</span>
              </div>
              <div v-for="(cls, i) in fusionGain.classes" :key="cls" class="attention-row" role="row">
                <span role="cell">{{ cls }}</span>
                <span role="cell" class="attention-cell">{{ fusionGain.image_only[i].toFixed(3) }}</span>
                <span role="cell" class="attention-cell">{{ fusionGain.no_cross_attention[i].toFixed(3) }}</span>
                <span role="cell" class="attention-cell">{{ fusionGain.full_fusion[i].toFixed(3) }}</span>
                <span role="cell" class="attention-cell"
                      :class="fusionGain.raw_module_gain[i] > 0 ? 'delta-up' : fusionGain.raw_module_gain[i] < 0 ? 'delta-down' : ''">
                  {{ fusionGain.raw_module_gain[i] === 0 ? '—' : (fusionGain.raw_module_gain[i] > 0 ? '+' : '') + fusionGain.raw_module_gain[i].toFixed(4) }}
                </span>
                <span role="cell" class="attention-cell"
                      :class="fusionGain.gated_module_gain[i] > 0 ? 'delta-up' : fusionGain.gated_module_gain[i] < 0 ? 'delta-down' : ''">
                  {{ fusionGain.gated_module_gain[i] === 0 ? '—' : (fusionGain.gated_module_gain[i] > 0 ? '+' : '') + fusionGain.gated_module_gain[i].toFixed(4) }}
                </span>
              </div>
            </div>
            <p class="score-guide">最大原始分差 {{ fusionGain.max_raw_gain.toFixed(4) }}（{{ fusionGain.top_effects[0]?.class }}）。请分别查看原始分差和门控后实际分差。</p>
          </div>
        </details>
        <details v-if="ablationData && ablationData.rows.length" class="ablation-details">
          <summary><strong>{{ ablationData.basis === 'final' ? '删除主诉词后的参考分变化' : '删除主诉词后的原始分变化' }}</strong></summary>
          <div class="ablation-block">
            <p class="score-guide">{{ ablationData.note }}</p>
            <div class="attention-matrix" role="table" aria-label="删除主诉词后九类融合分变化">
              <div class="attention-row attention-head" role="row">
                <span role="columnheader">删除主诉词</span>
                <span v-for="cls in ablationData.classes" :key="cls" role="columnheader">{{ cls }}</span>
              </div>
              <div v-for="row in ablationData.rows" :key="row.word" class="attention-row" role="row">
                <span role="cell">{{ row.word }}</span>
                <span v-for="(delta, ci) in row.deltas" :key="ci" role="cell" class="attention-cell"
                      :class="delta > 0 ? 'delta-up' : delta < 0 ? 'delta-down' : ''"
                      :title="`删除「${row.word}」→ ${ablationData.classes[ci]} ${delta >= 0 ? '+' : ''}${delta.toFixed(4)}`">
                  {{ delta === 0 ? '—' : (delta > 0 ? '+' : '') + delta.toFixed(3) }}
                </span>
              </div>
            </div>
          </div>
        </details>
      </template>
      <p v-else>本次未取得融合分数，可继续核对独立定位与主诉证据。</p>
    </section>
    <details v-if="localMedgemma && localMedgemma.status !== 'skipped'" class="fusion-panel local-medgemma">
      <summary><strong>本地 MedGemma 影像描述</strong><span class="score-guide">（点击展开英文读片原文）</span></summary>
      <template v-if="localMedgemma.status === 'completed'">
        <p>{{ hasMedgemmaEvidence ? '医师发起会诊时会自动带入本次影像线索；结构化中文线索见证据卡 MG1。' : '本次未提取到可用于会诊的结构化影像线索。' }}</p>
        <p class="local-review-note">以下为本地英文读片原文，仅供医师核对，非面向患者的正式描述：</p>
        <p class="local-review-text">{{ localMedgemma.text }}</p>
      </template>
      <p v-else>{{ medgemmaStatus[localMedgemma.status] || '本地复核不可用' }}。</p>
    </details>
    <p v-if="imageInfo && modelVersions.yolo_model" class="model-info">
      定位模型 {{ modelVersions.yolo_model }} · 覆盖 {{ Object.keys(modelVersions.yolo_classes || {}).length }} 类异常
    </p>
    <details v-if="patientHistory" class="patient-history"><summary>患者健康史</summary><p>{{ patientHistory }}</p></details>
    <div v-if="textSummary" class="text-summary">
      <strong>主诉与病程摘要</strong><p>{{ textSummary }}</p>
    </div>
    <MultimodalAlignment v-if="!sourceMatrix.length" :rows="alignment" interactive @reference="highlight" />
    <div v-if="!alignment.length && regionGroups.length" class="region-groups" aria-label="异常类别汇总">
      <button v-for="group in regionGroups" :key="group.label" type="button" @click="highlight(group.first)">
        {{ group.label }} · {{ group.regular }} 处定位<span v-if="group.candidate"> / {{ group.candidate }} 处候选</span>
      </button>
    </div>
    <div class="evidence-grid">
      <div class="image-panel">
        <div class="image-controls">
          <strong>影像预览</strong>
          <div v-if="layers.length > 1" class="layer-actions">
            <button v-for="layer in layers" :key="layer.id" type="button" :aria-pressed="viewLayer === layer.id" @click="viewLayer=layer.id">{{ layer.label }}</button>
          </div>
        </div>
        <svg v-if="displayImage && selectedRegion" class="region-preview" :viewBox="`0 0 ${imageInfo.width} ${imageInfo.height}`" :aria-label="selectedCard.title" role="img">
          <image :href="displayImage" :width="imageInfo.width" :height="imageInfo.height" :style="{filter: `brightness(${brightness}%) contrast(${contrast}%)`}" />
          <rect :x="selectedRegion.x1" :y="selectedRegion.y1" :width="selectedRegion.x2-selectedRegion.x1" :height="selectedRegion.y2-selectedRegion.y1" fill="none" stroke="#00eaff" stroke-width="3" vector-effect="non-scaling-stroke" />
        </svg>
        <img v-else-if="displayImage" :src="displayImage" :style="{filter: `brightness(${brightness}%) contrast(${contrast}%)`}" :alt="activeLayer?.label" />
        <div v-if="displayImage" class="image-controls" style="flex-wrap: wrap; gap: .5rem">
          <label>预览亮度 <input v-model.number="brightness" type="range" min="50" max="150" /></label>
          <label>预览对比度 <input v-model.number="contrast" type="range" min="50" max="150" /></label>
          <button type="button" @click="brightness = contrast = 100">复位</button>
        </div>
        <p v-else class="empty">本次没有可显示的影像</p>
        <small v-if="imageInfo" :title="imageInfo.sha256">已读取 {{ imageInfo.format }} · {{ imageInfo.width }} × {{ imageInfo.height }}<template v-if="imageInfo.sha256"> · 文件指纹 {{ imageInfo.sha256.slice(0, 12) }}</template></small>
        <small v-if="activeLayer">{{ activeLayer.description }}</small>
      </div>
      <div ref="cards" class="cards">
        <p v-if="!evidence.length" class="empty">该报告未保存结构化证据。</p>
        <button v-for="card in evidence" :key="card.id" type="button" class="card"
                :aria-pressed="selected === card.id" @click="selectCard(card.id)">
          <span><b>{{ card.title }}</b><span class="card-value">{{ card.region ? `置信分数 ${(card.region.confidence * 100).toFixed(1)}%` : card.value }}</span><small v-if="selected === card.id">{{ card.region ? card.value + ' · ' : '' }}{{ card.detail }}</small></span>
        </button>
      </div>
    </div>
    <figure v-if="quoteParts" class="quote">
      <figcaption>{{ selectedCard?.source === 'history' ? '健康史原文' : '主诉原文' }} · {{ selected }}</figcaption>
      <blockquote>{{ quoteParts[0] }}<mark>{{ quoteParts[1] }}</mark>{{ quoteParts[2] }}</blockquote>
    </figure>
    <section class="cloud-panel" aria-label="可选云端复核">
      <h3>AI 辅助会诊</h3>
      <p class="cloud-description">云端基于结构化证据复核。发送内容包括影像线索、模型分数及症状病史线索。原片、姓名、原始主诉和完整读片草稿保留在本机。</p>
      <p v-if="!cloudAvailable" class="notice">{{ cloudNotice }}</p>
      <div v-if="cloudAvailable || savedReviews.quick || savedReviews.deep" class="review-actions">
        <el-button v-for="mode in modes" :key="mode.id" :type="reviewMode === mode.id ? 'primary' : 'default'"
          :aria-pressed="reviewMode === mode.id" :disabled="!canStart(mode.id)" :loading="pendingMode === mode.id" @click="selectMode(mode.id)">
          {{ modeButtonLabel(mode) }}
        </el-button>
      </div>
      <ScreeningProgress v-if="pendingMode"
        :heading="pendingMode === 'deep' ? '三角色会诊' : '快速摘要'" busy
        :label="progressLabel[reviewStage] || '正在读取复核进度'"
        :steps="reviewSteps.map(step => step[1])" :active="reviewProgressIndex" progress-label="已完成的会诊阶段" />
      <div v-if="reconnectMode" role="status">
        复核进度连接已断开。<el-button link @click="emit('reconnect')">重新连接</el-button>
      </div>
      <div v-if="review && !pendingMode" class="review-results" aria-live="polite">
        <p><strong>{{ modeLabel }} · {{ reviewState[review.status] || '未完成' }}</strong>
          <span v-if="review.medgemma_included"> · 已纳入 MedGemma 影像线索</span>
          <span v-if="review.cached"> · 已保存的分析结果</span>
          <span v-else-if="review.calls != null"> · {{ review.calls }} 次云端调用 · {{ review.elapsed_ms }} ms</span>
        </p>
        <article v-for="role in review.results" :key="role.role" class="role-card">
          <h4>{{ role.role }}</h4>
          <template v-if="['completed', 'partial'].includes(role.status)">
            <p v-if="role.status === 'partial'" role="status">患者说明有缺项，可重新生成。</p>
            <div v-if="role.paragraphs?.length">
              <section v-for="(paragraph, index) in role.paragraphs" :key="index" class="review-paragraph">
                <h5>{{ paragraph.title }}</h5><p>{{ paragraph.text }}</p>
                <div class="references"><span>依据</span> <button v-for="id in paragraph.evidence_ids" :key="id" class="reference" type="button" @click="highlight(id)">{{ referenceLabel(id) }}</button></div>
              </section>
            </div>
            <template v-else>
              <p>{{ role.summary }}</p>
              <div class="references"><span>依据</span> <button v-for="id in role.evidence_ids" :key="id" class="reference" type="button" @click="highlight(id)">{{ referenceLabel(id) }}</button></div>
            </template>
            <p class="limitation"><strong>核对重点：</strong>{{ role.limitation }}</p>
          </template>
          <p v-else>{{ reviewState[role.status] || '未完成' }}</p>
        </article>
      </div>
    </section>
  </section>
</template>

<style scoped>
.workbench { color: #173541; }
.model-info { color:#536772; font-size:.85rem; }
.text-summary { margin:.7rem 0; padding:.65rem .8rem; background:#f3f8fa; border-radius:.4rem; }
.text-summary p { white-space:pre-wrap; overflow-wrap:anywhere; }
.workbench h3 { margin: 0 0 .3rem; font-size: 1.2rem; }
.workbench p { margin: .35rem 0 .75rem; }
.report-status { color: #28566a; padding: .55rem .7rem; border-left: 3px solid #4d8aa5; background: #edf6fa; }
.fusion-panel { margin:.95rem 0; padding:1rem; border:1px solid #c4dce9; border-radius:.85rem; background:linear-gradient(140deg,#eaf5fb,#f8fcfd 65%); }
.fusion-panel summary { cursor:pointer; }
.effusion-compare { margin-top:1rem; padding:1rem; background:white; border:1px solid #c9e0ef; border-radius:.7rem; }
.effusion-compare header { display:flex; gap:.7rem; align-items:center; flex-wrap:wrap; color:#194867; }
.effusion-compare header span { font-size:.82rem; color:#245d88; background:#e4f3ff; border-radius:1rem; padding:.15rem .6rem; }
.effusion-compare p { font-size:.9rem; line-height:1.6; margin:.55rem 0 0; color:#496274; }
.comparison-values { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,9rem),1fr)); gap:.5rem; margin-top:.65rem; }
.comparison-values div { padding:.6rem .85rem; background:#f2f7fc; border-radius:.45rem; font-size:.9rem; color:#375670; }
.comparison-values b { display:block; font-size:1.25rem; font-variant-numeric:tabular-nums; color:#134a70; }
.fusion-inputs { display:flex; flex-wrap:wrap; gap:.55rem; margin:.75rem 0 .65rem; }
.fusion-inputs div { display:flex; align-items:center; gap:.55rem; padding:.2rem .58rem; border-radius:.46rem; background:#fff; border:1px solid #d3e7ee; }
.fusion-inputs dt { color:#36576d; font-size:.8rem; }
.fusion-inputs dd { margin:0; color:#12486a; font:700 1.12rem/1.35 system-ui,sans-serif; font-variant-numeric:tabular-nums; }
.score-guide { font-size:.8rem; color:#496576; }
.score-guide i { display:inline-block; margin:0 .15rem; height:.69rem; width:2px; border-radius:1px; background:#173b57; vertical-align:baseline; }
.fusion-scores { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:.55rem; margin:.65rem 0 0; padding:0; list-style:none; }
.fusion-scores li { display:grid; grid-template-columns:1fr auto; align-items:center; gap:.5rem; padding:.6rem .72rem; border:1px solid #d7e8ee; border-radius:.57rem; background:white; }
.final-score { color:#20577b; font:650 1.18rem/1.2 system-ui,sans-serif; font-variant-numeric:tabular-nums; }
.score-track { grid-column:span 2; position:relative; height:5px; border-radius:20px; background:#e4eff5; }
.score-track i { display:block; height:100%; border-radius:20px; background:linear-gradient(90deg,#3a8fcb,#38b5bb); }
.score-track .score-baseline { position:absolute; width:2px; height:9px; top:-2px; transform:translateX(-50%); background:#173b57; }
.score-track .score-ref-05 { position:absolute; left:50%; width:1px; height:9px; top:-2px; background:#c97a1a; opacity:.75; }
.score-guide .hint { display:inline-block; width:1rem; height:1rem; line-height:1rem; text-align:center; border-radius:50%; background:#dbe9ef; color:#28566a; font-size:.75rem; cursor:help; }
.score-breakdown { grid-column:span 2; display:flex; flex-wrap:wrap; justify-content:space-between; gap:.15rem .6rem; color:#526976; font-variant-numeric:tabular-nums; }
.score-breakdown b { color:#1f5878; }
.source-matrix { margin:.9rem 0 0; border:1px solid #d7e8ee; border-radius:.5rem; overflow:hidden; font-size:.85rem; }
.matrix-head, .matrix-row { display:grid; grid-template-columns:1.2fr 1.6fr 1.2fr .7fr 1.2fr; gap:.35rem; padding:.45rem .65rem; align-items:center; }
.matrix-head { background:#edf5f8; color:#28566a; font-weight:600; }
.matrix-row { border-top:1px solid #e1eaed; color:#173541; }
.matrix-row small { color:#5a6c74; }
.signal { font-size:.9rem; color:#b6c4ca; }
.signal.on { color:#2a9d64; }
.attention-alignment { margin:.9rem 0 0; padding:.55rem .7rem; border:1px solid #c4dce9; border-radius:.5rem; background:#f7fbfd; }
.attention-alignment summary { cursor:pointer; color:#1a4f66; font-size:.9rem; }
.attention-takeaway { color:#245761; font-weight:400; }
.attention-matrix { margin:.6rem 0; border:1px solid #d7e8ee; border-radius:.4rem; overflow:auto; font-size:.8rem; }
.attention-row { display:grid; grid-template-columns:minmax(7rem,1.4fr) repeat(auto-fit,minmax(5rem,1fr)); }
.attention-row > span { padding:.35rem .45rem; border-top:1px solid #e1eaed; border-right:1px solid #e1eaed; }
.attention-head { background:#edf5f8; color:#28566a; font-weight:600; }
.attention-col { display:flex; flex-direction:column; align-items:center; gap:.25rem; cursor:pointer; font-size:.72rem; line-height:1.2; }
.attention-crop { display:block; width:44px; height:44px; border:1px solid #b8d4de; border-radius:3px; background-color:#eef4f6; }
.attention-cell { text-align:center; font-variant-numeric:tabular-nums; border-radius:2px; cursor:pointer; }
.attention-row.attention-negated { opacity:.55; filter:grayscale(.7); }
.attention-row.attention-negated > span:first-child { text-decoration:line-through; text-decoration-color:#8aa0a8; }
.attention-top { margin:.4rem 0 0; padding-left:1.1rem; color:#3c5a68; font-size:.8rem; }
.attention-top li { margin:.2rem 0; }
.ablation-details { margin:.6rem 0 0; color:#1a4f66; }
.ablation-details > summary { cursor:pointer; font-size:.9rem; }
.ablation-details > summary .score-guide { display:inline; margin-left:.25rem; }
.ablation-details .ablation-block { margin:.5rem 0 0; padding-top:.45rem; border-top:1px dashed #c4dce9; font-size:.86rem; }
.ablation-block .attention-row { grid-template-columns:minmax(6rem,1.2fr) repeat(9,minmax(3.6rem,1fr)); }
.ablation-block .attention-cell { cursor:default; background:transparent; }
.ablation-block .delta-up { color:#a63d2f; }
.ablation-block .delta-down { color:#1a6a8a; }
.fusion-gain-block { margin:.8rem 0 0; padding-top:.55rem; border-top:1px dashed #c4dce9; color:#1a4f66; font-size:.86rem; }
.fusion-gain-block .attention-row { grid-template-columns:minmax(5.5rem,1.1fr) repeat(5,minmax(4.2rem,1fr)); }
.fusion-gain-block .attention-cell { cursor:default; background:transparent; }
.fusion-gain-block .delta-up { color:#a63d2f; }
.fusion-gain-block .delta-down { color:#1a6a8a; }
.local-review-text { white-space:pre-wrap; overflow-wrap:anywhere; }
.local-review-note { font-size:.8rem; color:#5c6a71; margin:.4rem 0 .2rem; }
.patient-history { margin: .5rem 0 .8rem; padding:.65rem .85rem; border:1px solid #d8e4e8; border-radius:.4rem; }
.patient-history summary { cursor:pointer; font-weight:600; }.patient-history p { white-space:pre-wrap; }
.workbench-head, .image-controls, .review-actions { display: flex; flex-wrap: wrap; justify-content: space-between; gap: .5rem; align-items: center; }
.metric { background: #edf6f6; color: #245761; padding: .35rem .65rem; border-radius: .35rem; font-variant-numeric: tabular-nums; }
.notice { padding: .65rem .85rem; background: #fff6df; color: #664710; border-radius: .35rem; }
.evidence-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: .85rem; }
.image-panel, .quote, .cloud-panel { border: 1px solid #d8e4e8; border-radius: .55rem; padding: .8rem; }
.image-panel img { display: block; width: 100%; max-height: 380px; margin: .75rem 0; object-fit: contain; background: #18262b; border-radius: .25rem; }
.region-preview { display: block; width: 100%; height: 380px; margin: .75rem 0; background: #18262b; border-radius: .25rem; }
.region-groups { display: flex; flex-wrap: wrap; gap: .45rem; margin: .8rem 0; }
.region-groups button { padding: .45rem .7rem; color: #126775; background: #e9f6f6; border: 1px solid #b9dce0; border-radius: .35rem; cursor: pointer; }
.image-panel small, .card small { display: block; color: #4e636b; }
.empty { background: #f0f5f6; text-align: center; padding: 2rem .5rem; }
.cards { display: grid; gap: .45rem; align-content: start; max-height: 415px; overflow: auto; }
.card { display: block; width: 100%; background: #f6fafb; color: inherit; border: 1px solid #d8e4e8; border-radius: .45rem; text-align: left; padding: .5rem .65rem; cursor: pointer; }
.layer-actions { display:flex; flex-wrap:wrap; gap:.3rem; }.layer-actions button { border:1px solid #c1d5dd; background:white; color:#28566a; border-radius:.3rem; padding:.3rem .45rem; cursor:pointer; }.layer-actions button[aria-pressed=true] { background:#1a6a81; color:white; }
.card[aria-pressed="true"] { border-color: #126775; background: #e9f6f6; }
.card-id { font-weight: 700; color: #126775; }
.card-value { display: block; margin: .12rem 0; }
.quote { margin: .7rem 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.quote blockquote { margin: .35rem 0 0; font-size: inherit; }
.cloud-panel { margin-top: .85rem; }
.review-actions { justify-content: flex-start; }
.role-card { padding: .6rem .8rem; margin-top: .5rem; background: #f6fafb; border: 1px solid #d8e4e8; border-radius: .4rem; }
.role-card h4 { margin: 0; font-size: 1rem; }
.review-paragraph { border-top: 1px solid #dce8eb; margin-top: .65rem; padding-top: .65rem; }
.review-paragraph h5 { margin: 0; font-size: .95rem; color: #245761; }
.review-paragraph p, .role-card p { line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; }
.references { font-size: .84rem; color: #46646b; }
.limitation { border-top: 1px solid #dce8eb; padding-top: .55rem; margin-top: .6rem; }
.reference { color: #126775; border: 1px solid #aac9cc; background: #fff; border-radius: .3rem; margin: .2rem .3rem .1rem 0; cursor: pointer; }
@media (max-width: 650px) { .evidence-grid { grid-template-columns: 1fr; } .fusion-scores { grid-template-columns:repeat(2,minmax(0,1fr)); } }
@media (max-width: 410px) { .fusion-scores { grid-template-columns:1fr; } }
</style>
