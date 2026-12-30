import { mount } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';
import EvidenceWorkbench from './EvidenceWorkbench.vue';

const evidence = [{ id: 'T1', kind: 'text', title: '发热', value: '疑似否认', detail: '请复核', span: [3, 5] }];

function render(props = {}) {
  return mount(EvidenceWorkbench, {
    props: { evidence, complaint: '🙋否认发热', ...props },
    global: { stubs: { ElButton: { template: '<button><slot /></button>' } } },
  });
}

describe('evidence workbench', () => {
  it('keeps the separate experimental baseline out of the nine rows and old reports', async () => {
    const base = { status: 'completed', scores: [], roi_count: 0, complaint_tokens: 0 };
    const view = render({ regionalFusion: base });
    expect(view.find('.effusion-compare').exists()).toBe(false);
    const exp = { status: 'completed', cues: ['dyspnea'], image_score: .54365, score: .51365,
      delta: -.03, localized: false, limit: .03 };
    await view.setProps({ regionalFusion: { ...base, effusion_experiment: exp } });
    const card = view.get('.effusion-compare');
    expect(card.text()).toContain('气短');
    expect(card.findAll('b').map(el => el.text())).toEqual(['0.54365', '-0.03000', '0.51365']);
    expect(view.findAll('.fusion-scores li')).toHaveLength(0);
    await view.setProps({ regionalFusion: { ...base, effusion_experiment: { ...exp, cues: [], delta: 0, score: .54365 } } });
    expect(card.text()).toContain('沿用实验影像基线');
    await view.setProps({ regionalFusion: { ...base, effusion_experiment: { status: 'unavailable' } } });
    expect(view.find('.effusion-compare').exists()).toBe(false);
    expect(view.text()).toContain('九类评分已保留');
    view.unmount();
  });

  it('separates review evidence from terms actually used for each score', () => {
    const view = render({
      alignment: [{ class_name: 'Nodule', label: '结节', official_count: 1, regular_count: 1,
        context_terms: ['咳嗽'], qualified_context: ['咯血（否认）'], evidence_ids: [] },
        { class_name: 'Effusion', label: '胸腔积液', context_terms: ['胸痛', '咳嗽'], evidence_ids: [] }],
      regionalFusion: { status: 'completed', roi_count: 1, complaint_tokens: 1, text_used: true,
        coverage: { verified: true, scoring_terms: ['胸痛'], minimum_per_label: 5,
          review_only: [{ term: '咳嗽', reason: '训练集未覆盖' }] },
        scores: [
          { class: 'NoduleMass', label: '结节或肿块', score: 0.5, image_score: 0.5, complaint_delta: 0, scoring_terms: [] },
          { class: 'PleuralEffusion', label: '胸腔积液', score: 0.4, image_score: 0.39, complaint_delta: 0.01, scoring_terms: ['胸痛'] },
        ] },
    });
    const [nodule, effusion] = view.findAll('.matrix-row');
    expect(nodule.text()).toContain('正式 1 处');
    expect(nodule.text()).toContain('咯血（否认）');
    expect(effusion.text()).toContain('胸痛（评分）');
    expect(effusion.text()).toContain('咳嗽（核对）');
    expect(view.text()).toContain('咳嗽（训练集未覆盖）');
    view.unmount();
  });

  it('keeps the local evidence available offline and highlights the original text', async () => {
    const view = render();
    expect(view.text()).toContain('云端未配置');
    expect(view.find('.review-actions').exists()).toBe(false);
    await view.get('.card').trigger('click');
    expect(view.get('mark').text()).toBe('发热');
  });

  it('renders multi-category alignment with clickable original evidence', async () => {
    const alignment = [{ class_name:'Pneumothorax', label:'气胸', regular_count:1, candidate_count:0,
      max_confidence:0.8, text_status:'未明确提及', context_terms:['发热'],
      relation:'影像提示，主诉含相关复核线索', evidence_ids:['T1'] }];
    const view = render({alignment, textSummary:'否认发热'});
    expect(view.get('table').text()).toContain('气胸');
    expect(view.get('table').text()).toContain('80.0%');
    await view.get('table button').trigger('click');
    expect(view.get('mark').text()).toBe('发热');
  });

  it('starts a review directly when the treating doctor clicks the review button', async () => {
    const view = render({cloudAvailable: true});
    const deep = view.findAll('.review-actions button')[1];
    expect(deep.element.disabled).toBe(false);
    expect(view.find('input[type="checkbox"]').exists()).toBe(false);
    await deep.trigger('click');
    expect(view.emitted('review')).toEqual([['deep']]);
  });

  it('allows an authorized refresh with MedGemma without opening its local draft', async () => {
    const source = {id:'MG1', kind:'image', title:'MedGemma · 本地影像描述', value:'肺实变（提示）'};
    const view = render({cloudAvailable:true, evidence:[...evidence, source],
      savedReviews:{deep:{status:'completed'}}, localMedgemma:{status:'completed',text:'Local draft'}});
    const pending = view.findAll('.review-actions button')[1];
    expect(pending.text()).toBe('重新生成三角色会诊');
    expect(pending.element.disabled).toBe(false);
    expect(view.get('.local-medgemma').element.open).toBe(false);
    await pending.trigger('click');
    expect(view.emitted('review')).toEqual([['deep']]);
    await view.setProps({savedReviews:{deep:{status:'completed', medgemma_included:true, patient_draft_version:2}}});
    expect(view.findAll('.review-actions button')[1].text()).toBe('查看三角色会诊');
  });

  it('uses one button per mode and switches saved reviews without a new cloud call', async () => {
    const quick = {status:'completed', patient_draft_version:2, results: [{role:'快速摘要',status:'completed',summary:'摘要',limitation:'核对体温',evidence_ids:['T1']}]};
    const deep = {status:'completed', patient_draft_version:2, results: [{role:'主诉与病程梳理',status:'completed',limitation:'核对原文', paragraphs:[{title:'症状说明',text:'主诉否认发热。',evidence_ids:['T1']}]}]};
    const view = render({cloudAvailable:true, savedReviews:{quick,deep}, review:deep, reviewMode:'deep'});
    const buttons = view.findAll('.review-actions button');
    expect(buttons.map(button => button.text())).toEqual(['查看快速摘要','查看三角色会诊']);
    expect(view.find('[role="progressbar"]').exists()).toBe(false);
    expect(view.text()).toContain('三角色会诊 · 分析已完成');
    expect(view.get('.review-paragraph').text()).toContain('T1 发热');
    await view.get('.review-paragraph .reference').trigger('click');
    expect(view.get('mark').text()).toBe('发热');
    await buttons[0].trigger('click');
    expect(view.emitted('view-review')).toEqual([['quick']]);
    expect(view.emitted('review')).toBeUndefined();
    await view.setProps({pendingMode:'deep', reviewStage:'synthesis'});
    expect(view.findAll('.review-actions button').every(button => button.element.disabled)).toBe(true);
    expect(view.find('.review-results').exists()).toBe(false);
    expect(view.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('1');
    expect(view.get('.screening-progress').text()).toContain('跨模态证据汇总');
    await view.setProps({pendingMode:'', reviewStage:''});
    expect(view.find('[role="progressbar"]').exists()).toBe(false);
    expect(view.find('.review-results').exists()).toBe(true);
  });

  it('shows candidate and classifier attention as distinct image layers', async () => {
    const view = render({image:'data:image/png;base64,original',candidateImage:'data:image/png;base64,candidate',attentionImage:'data:image/png;base64,attention'});
    expect(view.get('img').attributes('alt')).toBe('低置信候选');
    await view.findAll('.layer-actions button').find(button=>button.text()==='分类解释图').trigger('click');
    expect(view.get('img').attributes('src')).toContain('attention');
    expect(view.text()).toContain('不代表准确病变位置或边界');
  });

  it('opens the original image when classifier attention is the only overlay', async () => {
    const view = render({image:'data:image/png;base64,original', attentionImage:'data:image/png;base64,attention',
      regionalFusion:{status:'completed', roi_count:0, complaint_tokens:0, scores:[{class:'Atelectasis',label:'肺不张',score:0.4,image_score:0.4,complaint_delta:0}]}});
    expect(view.get('img').attributes('alt')).toBe('原片');
    expect(view.find('[role="progressbar"]').exists()).toBe(false);
    expect(view.get('.fusion-panel').text()).toContain('本次分数由影像支路给出');
    expect(view.get('.fusion-scores .final-score').text()).toBe('0.400');
    expect(view.get('.score-breakdown').text()).toContain('主诉修正 +0.000');
  });
});

it('keeps no-box fusion scores and negative MedGemma findings separate', () => {
  const view = mount(EvidenceWorkbench, {
    props: {
      imageInfo: { format: 'JPEG', width: 512, height: 512 },
      evidence: [
        { id: 'S1', kind: 'image', title: '影像筛查与下一步', value: '本次辅助筛查暂无明确影像异常线索' },
        { id: 'MG1', kind: 'image', title: '本地描述', value: '胸腔积液（描述未见）；气胸（描述未见）' },
      ],
      regionalFusion: { status: 'completed', roi_count: 0, complaint_tokens: 0, scores: [
        { label: '肺气肿', class: 'Emphysema', score: 0.583, image_score: 0.583, complaint_delta: 0 },
        { label: '气胸', class: 'Pneumothorax', score: 0.15, image_score: 0.15, complaint_delta: 0 },
      ] },
    },
    global: { stubs: { ElButton: true } },
  });
  expect(view.text()).toContain('本次没有可对应的 YOLO 正式定位');
  expect(view.text()).not.toContain('与 YOLO 正式定位对应的最高融合参考分');
  expect(view.findAll('.matrix-row')[1].findAll('[role="cell"]')[3].text()).toBe('描述未见');
  expect(view.text()).toContain('本次辅助筛查暂无明确影像异常线索');
  view.unmount();
});
