'use strict';

/* =========================================================
   工作区控制台  原生 JavaScript 前端
   仅通过 /api/console 与 /api/system 访问后端，不直接接触 SQLite 或项目文件。
   ========================================================= */

/* ---------- 中文文案映射 ---------- */
const STATUS_LABELS = {
  active: '活动', deleted: '已删除', never_scanned: '从未扫描',
  ok: '正常', success: '成功', completed: '已完成', running: '运行中', failed: '失败',
  pending: '待处理', accepted: '已接受', rejected: '已拒绝', error: '错误',
  review_required: '需要审查', reviewed: '已审查', open: '打开', closed: '关闭',
  active_state: '活动', superseded: '已取代', draft: '草稿', unknown: '未知',
};

const KIND_LABELS = {
  file: '文件', symbol: '符号', class: '类', function: '函数', method: '方法',
  module: '模块', import: '导入', variable: '变量', async_function: '异步函数',
  problem: '问题', goal: '目标', implementation: '实现', runtime: '运行时', other: '其他',
};

const RELATION_LABELS = {
  imports: '导入', calls: '调用', called_by: '被调用', tests: '测试', tested_by: '被测试',
  contains: '包含', implements: '实现', realized_by: '由实现', derives: '推导',
  conflict: '冲突', supports: '支持', related_to: '相关', depends_on: '依赖', part_of: '属于',
};

const OBJECT_TYPE_LABELS = {
  problem: '问题', goal: '目标', module: '模块', implementation: '实现',
  file: '文件', symbol: '符号', tag: '标签', annotation: '注释', relation: '关系',
};

const SEARCH_MODE_LABELS = { text: '正文', name: '名称', path: '路径', metadata: '元数据' };

const PROVENANCE_LABELS = { Human: '人工', AI: 'AI', System: '系统', human: '人工' };

const METRIC_LABELS = {
  projects: '项目数', project_count: '项目数', active_files: '活动文件', deleted_files: '已删除文件',
  files: '文件数', file_count: '文件数', symbols: '符号数', symbol_count: '符号数',
  relations: '关系数', relation_count: '关系数', operations: '操作日志', operation_count: '操作日志',
  token_total: '累计 Token', tokens: 'Token', total_tokens: 'Token 总数', token_count: 'Token 数',
  semantic_problems: '语义问题', semantic_goals: '语义目标', semantic_modules: '语义模块',
  semantic_implementations: '语义实现', semantic_tags: '语义标签', semantic_annotations: '语义注释',
  semantic_relations: '语义关系', semantic_history: '语义历史', semantic_drift: '语义漂移',
  reviews_required: '需要审查', gateway_sessions: '网关会话', gateway_rejections: '网关拒绝',
  gateway_requests: '网关请求', gateway_reads: '网关读取', scans: '扫描次数', scan_runs: '扫描运行',
  failed_runs: '失败扫描', index_runs: '索引运行', audit_operations: '审计操作',
  audit_tokens: '审计 Token', audit_decisions: '审计决策', audit_changes: '审计变更',
  database: '数据库', workspace: '工作区', projects_by_status: '按状态统计项目',
  index_status: '索引状态', root_exists: '根目录存在', last_run_id: '最近运行 ID',
  status: '状态', version: '版本', path: '路径', size: '大小', created_at: '创建时间',
  updated_at: '更新时间', modified_at: '修改时间', started_at: '开始时间', finished_at: '结束时间',
  project_id: '项目 ID', project_name: '项目名称', name: '名称', root_path: '根路径',
  schema_version: 'Schema 版本', schema: 'Schema', journal_mode: '日志模式',
  foreign_keys: '外键约束', integrity: '完整性', database_path: '数据库路径',
  counts: '计数', issues: '问题', healthy: '健康', ok: '正常',
  timestamp: '时间', agent: '代理', action: '操作', result: '结果', detail: '详情',
  task: '任务', max_items: '最大条数', item_count: '条目数', file_count_used: '使用文件数',
  decision: '决策', change_type: '变更类型', before: '变更前', after: '变更后', reason: '原因',
  operation: '操作', target: '目标', severity: '严重程度', message: '消息', description: '描述',
  code: '代码', suggestion: '建议', healthy_counts: '健康计数',
  semantic: '语义', scans: '扫描', gateway: '网关', audit: '审计',
  active: '活动', deleted: '已删除', total: '总计', runs: '运行次数', failed: '失败',
  warnings: '警告', sessions: '会话数', usage_rows: '使用记录', file_reads: '文件读取',
  problems: '问题', goals: '目标', modules: '模块', implementations: '实现',
  annotations: '注释', history: '历史', drift: '漂移', tags: '标签',
  exists: '是否存在', name: '名称', phase: '阶段', files_active: '活动文件',
  files_deleted: '已删除文件', semantic_objects: '语义对象', healthy_counts: '健康计数',
};

const COLUMN_LABELS = {
  operation_id: '操作 ID', timestamp: '时间', created_at: '创建时间', updated_at: '更新时间',
  agent: '代理', action: '操作', result: '结果', detail: '详情', project_id: '项目 ID',
  token_id: 'Token ID', total_tokens: 'Token 总数', task: '任务', item_count: '条目数',
  decision_id: '决策 ID', decision: '决策', rationale: '依据', change_id: '变更 ID',
  change_type: '变更类型', before: '变更前', after: '变更后', reason: '原因',
  source_type: '源类型', source_id: '源 ID', target_type: '目标类型', target_id: '目标 ID',
  relation_type: '关系类型', confidence: '置信度', kind: '类型', id: 'ID', path: '路径',
  name: '名称', language: '语言', size: '大小', status: '状态', file_id: '文件 ID',
  symbol_id: '符号 ID', qualified_name: '限定名', start_line: '起始行', end_line: '结束行',
  run_id: '运行 ID', scanned_count: '已扫描', added_count: '新增', changed_count: '变更',
  moved_count: '移动', deleted_count: '删除', warning_count: '警告', error_message: '错误信息',
  implementation_id: '实现 ID', observed_meaning: '实际含义', evidence: '证据',
  tag_id: '标签 ID', tag: '标签', rationale: '依据', provenance: '来源', actor: '操作者',
  state: '状态', annotation_id: '注释 ID', meaning: '含义', object_type: '对象类型',
  object_id: '对象 ID', review_required: '需要审查', origin_type: '来源类型',
  reason_trigger: '触发条件', reason_gap: '缺口', reason_response: '响应',
  version: '版本', event_type: '事件类型', snapshot: '快照',
  audit_id: '审计 ID', purpose: '用途', input_tokens: '输入 Token', output_tokens: '输出 Token',
  cache_tokens: '缓存 Token', context_sources: '上下文来源', alternatives: '备选方案',
  uncertainty: '不确定性', file_path: '文件路径', before_hash: '变更前哈希',
  after_hash: '变更后哈希', test_result: '测试结果', drift_id: '漂移 ID',
  declared_meaning: '声明含义', evidence: '证据',
};

/* ---------- 基础工具 ---------- */
const $ = (selector, root) => (root || document).querySelector(selector);
const $$ = (selector, root) => Array.from((root || document).querySelectorAll(selector));

function esc(value) {
  if (value === null || value === undefined) return '';
  return String(value).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
}

function textValue(value) {
  if (value === null || value === undefined || value === '') return '';
  if (typeof value === 'object') return esc(JSON.stringify(value));
  return esc(value);
}

function zh(map, value) {
  if (value === null || value === undefined || value === '') return '';
  return map[value] || map[String(value)] || String(value);
}

function statusLabel(value) {
  if (value === null || value === undefined || value === '') return '未知';
  return STATUS_LABELS[value] || STATUS_LABELS[String(value)] || '未知状态';
}

function statusBadge(value, extraClass) {
  const label = statusLabel(value);
  let cls = 'badge ';
  if (['active', 'ok', 'success', 'completed', 'accepted', 'reviewed'].includes(String(value))) cls += 'ok';
  else if (['running', 'pending', 'review_required'].includes(String(value))) cls += 'warn';
  else if (['failed', 'error', 'rejected', 'deleted'].includes(String(value))) cls += 'danger';
  else cls += 'muted';
  if (extraClass) cls += ' ' + extraClass;
  const raw = value === null || value === undefined ? '' : String(value);
  return `<span class="${cls}"${raw ? ` title="原始值：${esc(raw)}"` : ''}>${esc(label)}</span>`;
}

function objectTypeLabel(value) {
  return OBJECT_TYPE_LABELS[value] || (value ? String(value) : '未知');
}

function relationLabel(value) {
  return RELATION_LABELS[value] || (value ? String(value) : '关系');
}

function kindLabel(value) {
  return KIND_LABELS[value] || (value ? String(value) : '对象');
}

function provenanceLabel(value) {
  return PROVENANCE_LABELS[value] || (value ? String(value) : '');
}

function reasonLabel(value) {
  if (!value) return '';
  const text = String(value);
  if (text === 'text search') return '正文搜索';
  if (text.startsWith('relation:')) return `关系：${relationLabel(text.slice('relation:'.length))}`;
  if (text.startsWith('semantic:')) return `语义：${text.slice('semantic:'.length)}`;
  return text;
}

function labelOf(key) {
  if (METRIC_LABELS[key]) return METRIC_LABELS[key];
  if (COLUMN_LABELS[key]) return COLUMN_LABELS[key];
  return String(key);
}

function formatBytes(bytes) {
  const n = Number(bytes);
  if (!Number.isFinite(n) || n < 0) return '';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function formatTime(value) {
  if (value === null || value === undefined || value === '') return '';
  let date;
  if (typeof value === 'number' || /^\d+$/.test(String(value))) {
    const num = Number(value);
    if (num > 1e15) date = new Date(num / 1e6);          // 纳秒
    else if (num > 1e12) date = new Date(num);            // 毫秒
    else if (num > 1e9) date = new Date(num * 1000);      // 秒
    else date = new Date(num);
  } else {
    date = new Date(value);
  }
  if (Number.isNaN(date.getTime())) return esc(String(value));
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

function formatScore(value, digits) {
  const number = Number(value);
  if (!Number.isFinite(number)) return '';
  return number.toFixed(digits === undefined ? 3 : digits);
}

function shortHash(value) {
  if (!value) return '';
  const text = String(value);
  return text.length > 16 ? `${text.slice(0, 16)}` : text;
}

function loadingHtml(message) {
  return `<div class="loading"><span class="spinner" aria-hidden="true"></span>${esc(message || '正在加载')}</div>`;
}

function emptyHtml(title, hint) {
  return `<div class="empty"><strong>${esc(title)}</strong>${hint ? esc(hint) : ''}</div>`;
}

function noticeHtml(kind, message) {
  return `<div class="notice ${kind}">${esc(message)}</div>`;
}

function kvHtml(pairs) {
  const rows = pairs.filter(Boolean).map((pair) => {
    const value = pair[1] === null || pair[1] === undefined || pair[1] === '' ? '' : pair[1];
    return `<dt>${esc(pair[0])}</dt><dd>${value}</dd>`;
  });
  if (!rows.length) return '';
  return `<dl class="kv">${rows.join('')}</dl>`;
}

function tableHtml(columns, rows) {
  if (!rows || !rows.length) return '';
  const head = columns.map((c) => `<th class="${c.cls || ''}">${esc(c.label)}</th>`).join('');
  const body = rows.map((row) => {
    const cells = columns.map((c) => {
      // 各调用点已经用 esc() 转义数据；这里默认按受信任的 HTML 片段输出，
      // 以便状态徽章、按钮等结构化单元格正常渲染。
      const raw = row[c.key];
      const content = c.render ? c.render(row)
        : (raw === null || raw === undefined || raw === '' ? '' : String(raw));
      return `<td class="${c.cls || ''}">${content}</td>`;
    }).join('');
    const actionAttrs = row.__action
      ? ` data-action="${esc(row.__action)}" data-id="${esc(row.__actionId || '')}"${
          row.__actionType ? ` data-type="${esc(row.__actionType)}"` : ''
        } tabindex="0"`
      : '';
    return `<tr class="${row.__rowClass || ''}"${actionAttrs}>${cells}</tr>`;
  }).join('');
  return `<div class="table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

function metricCard(key, value) {
  let display;
  if (value === null || value === undefined) display = '';
  else if (typeof value === 'boolean') display = value ? '是' : '否';
  else if (typeof value === 'number') display = String(value);
  else display = String(value);
  return `<div class="metric"><div class="label" title="${esc(key)}">${esc(labelOf(key))}</div><div class="value break${display.length > 24 ? ' long' : ''}" title="${esc(display)}">${esc(maskPath(display))}</div></div>`;
}

function flattenMetrics(obj, prefix) {
  const out = [];
  if (!obj || typeof obj !== 'object') return out;
  Object.entries(obj).forEach(([key, value]) => {
    const label = prefix ? `${labelOf(prefix)}  ${labelOf(key)}` : labelOf(key);
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      out.push(...flattenMetrics(value, key));
    } else if (Array.isArray(value)) {
      out.push([label, `${value.length} 项`]);
    } else {
      out.push([label, value]);
    }
  });
  return out;
}

/* ---------- API 客户端 ---------- */
const API_BASE = '';

async function api(path, options) {
  const opts = options || {};
  const init = { method: opts.method || 'GET', headers: {} };
  if (opts.body !== undefined && opts.body !== null) {
    init.headers['Content-Type'] = 'application/json; charset=utf-8';
    init.body = JSON.stringify(opts.body);
  }
  let response;
  try {
    response = await fetch(API_BASE + path, init);
  } catch (error) {
    throw new Error('无法连接到本地控制台服务。请确认已执行 python -m DASHBOARD.backend --port 8765。');
  }
  const raw = await response.text();
  let payload = null;
  if (raw) {
    try { payload = JSON.parse(raw); }
    catch (error) { throw new Error(`服务返回了无法解析的响应（HTTP ${response.status}）。`); }
  }
  if (payload && typeof payload === 'object' && Object.prototype.hasOwnProperty.call(payload, 'ok')) {
    if (payload.ok === false) {
      throw new Error(payload.error ? String(payload.error) : '请求被服务拒绝。');
    }
    return payload.data;
  }
  if (!response.ok) {
    const message = payload && payload.error ? String(payload.error) : `请求失败（HTTP ${response.status}）。`;
    throw new Error(message);
  }
  if (payload && typeof payload === 'object' && payload.error) throw new Error(String(payload.error));
  return payload;
}

function projectPath(projectId, suffix) {
  return `/api/console/projects/${encodeURIComponent(projectId)}${suffix || ''}`;
}

function objectPath(objectId) {
  return projectPath(state.activeProjectId, `/objects/${encodeURIComponent(objectId)}`);
}

/* ---------- 全局界面状态 ---------- */
const state = {
  page: 'projects',
  codeTab: 'search',
  semanticTab: 'problem',
  systemTab: 'overview',
  activeProjectId: null,
  activeStatus: null,
  projectUml: null,
  currentUmlNode: null,
  currentUmlContext: null,
  currentUmlTask: null,
  pgmiView: 'tree',
  pgmiData: null,
  projects: [],
  files: [],
  symbols: [],
  searchResults: [],
  relationsObjectId: null,
  relationsData: null,
  semanticObjects: { problem: [], goal: [], module: [], implementation: [] },
  semanticSearchResults: [],
  drift: [],
  tags: [],
  annotations: [],
  detailTags: [],
  detailAnnotations: [],
  fileFilter: '',
  showDeleted: false,
  contextPackage: null,
  contextRawText: '',
  busyCount: 0,
  currentSemanticDetail: null,
  currentModuleMeaning: null,
  /* 实验 */
  experimentTab: 'list',
  activeExperimentId: null,
  experiments: [],
  experimentDefaults: null,
  experimentSummary: null,
  experimentDetail: null,
  experimentTasks: null,
  experimentRuns: [],
  activeRunId: null,
  activeRunTrace: null,
  runDetail: null,
  taskDetail: null,
  runWorkspaceMode: 'both',
  runDebugMode: 'on',
};

/* ---------- 全局提示 ---------- */
let toastTimer = null;
function toast(message, kind) {
  const node = $('#toast');
  node.className = `toast show ${kind || 'ok'}`;
  node.textContent = message;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { node.className = 'toast'; }, 4200);
}

function showGlobalError(message) {
  const node = $('#globalNotice');
  node.className = 'notice error';
  node.textContent = message;
  node.style.display = 'block';
  node.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function showGlobalInfo(message, kind) {
  const node = $('#globalNotice');
  node.className = `notice ${kind || 'info'}`;
  node.textContent = message;
  node.style.display = 'block';
}

function clearGlobalNotice() {
  const node = $('#globalNotice');
  node.style.display = 'none';
  node.textContent = '';
}

function setBusy(on, label) {
  if (on) state.busyCount += 1; else state.busyCount = Math.max(0, state.busyCount - 1);
  const overlay = $('#overlay');
  if (state.busyCount > 0) {
    $('#overlayText').textContent = label || '正在加载';
    overlay.classList.add('open');
  } else {
    overlay.classList.remove('open');
  }
}

async function withBusy(label, task) {
  setBusy(true, label || '正在处理');
  try { return await task(); }
  finally { setBusy(false); }
}

function openModal(id) {
  const node = document.getElementById(id);
  if (!node) return;
  node.classList.add('open');
  document.body.style.overflow = 'hidden';
}

function markGuideSeen() {
  try { localStorage.setItem('workspaceConsole.guideSeen', '1'); } catch (error) { /* 忽略 */ }
}

function guideSeen() {
  try { return Boolean(localStorage.getItem('workspaceConsole.guideSeen')); } catch (error) { return false; }
}

/* ---------- 分步使用指南 ---------- */
const GUIDE_STEPS = [
  {
    title: '第 1 步：选一个项目',
    html: `<p>右上角「当前项目」下拉框决定后面所有页面看的是哪个仓库。</p>
      <p>选好之后回到「项目」页，先看顶部四个数字：<strong>项目 / 文件 / 符号 / 关系</strong>。它们告诉你这个仓库有多大、值得先看什么。</p>
      <p class="guide-tip">提示：路径默认显示为「本机路径 ⋯」，鼠标悬停才展开完整路径。</p>`,
  },
  {
    title: '第 2 步：看懂结构（三层）',
    html: `<p><strong>代码浏览</strong>：按文件、符号、关系查具体实现。</p>
      <p><strong>UML 图谱</strong>：先看 P→G→M→I 语义追溯，再看模块组件和文件依赖；点任意节点看它的目的与证据。</p>
      <p><strong>PGMI 协作</strong>：把「问题 → 目标 → 模块 → 实现」摊开，并排显示归属（人 / AI / 系统）、代码证据和待审漂移。</p>
      <p class="guide-tip">这三页是同一个事实的不同切面：代码事实 → 结构 → 意图。</p>`,
  },
  {
    title: '第 3 步：问一个真实问题',
    html: `<p>打开「上下文构建」，输入你真正想做的事（例如「给借阅增加续借」）。</p>
      <p>系统会按确定性规则挑出最少的文件和符号，而不是把整个仓库塞给模型。生成的上下文可以复制给任意 Agent。</p>
      <p class="guide-tip">读数是只读的；所有写操作都收在「写操作」折叠里。</p>`,
  },
  {
    title: '第 4 步：做对照实验',
    html: `<p>「实验」页跑 A/B 对照：同一任务、同一模型、同一提交，只改「有没有 Workspace」。</p>
      <p>结果看三件事：<strong>成本</strong>（token 折算）、<strong>质量</strong>（独立探针）、<strong>机制</strong>（Agent 有没有真的先查后改）。</p>
      <p>「系统」页可以查数据库、索引、审计和运行日志。</p>
      <p class="guide-tip">首次使用建议按 1 → 2 → 3 走一遍，再去看实验结论。</p>`,
  },
];
let guideStep = 0;

function renderGuideStep() {
  const body = $('#guideBody');
  if (!body) return;
  const total = GUIDE_STEPS.length;
  const step = GUIDE_STEPS[guideStep];
  body.innerHTML = `<div class="guide-step">
      <div class="guide-step-no">第 ${guideStep + 1} / ${total} 步</div>
      <h3>${esc(step.title)}</h3>
      ${step.html}
    </div>`;
  $('#guideProgress').textContent = `${guideStep + 1} / ${total}`;
  $('#guidePrev').disabled = guideStep === 0;
  $('#guideNext').style.display = guideStep === total - 1 ? 'none' : '';
  $('#guideFinish').style.display = guideStep === total - 1 ? '' : 'none';
}

function openGuide() {
  guideStep = 0;
  renderGuideStep();
  openModal('guideModal');
}

/** 路径默认隐藏：只显示「本机路径」，完整值放 title。 */
function maskPath(value) {
  const text = String(value === null || value === undefined ? '' : value);
  if (/^[A-Za-z]:[\\/]/.test(text) || text.startsWith('/')) return '本机路径 ⋯';
  return text;
}

function closeModal(id) {
  const node = document.getElementById(id);
  if (!node) return;
  node.classList.remove('open');
  if (!$('.modal-mask.open')) document.body.style.overflow = '';
}

function requireActiveProject() {
  if (!state.activeProjectId) {
    showGlobalError('请先在「项目」页选择当前项目，然后重试。');
    navigate('projects');
    return false;
  }
  return true;
}

/* ---------- 导航 ---------- */
function parseHash() {
  const parts = window.location.hash.replace(/^#\//, '').split('/').filter(Boolean);
  return { page: parts[0] || 'projects', sub: parts[1] || '' };
}

function navigate(page, options) {
  const opts = options || {};
  const sub = opts.sub || '';
  if (opts.skipHash && state.page === page && !sub) return;
  state.page = page;
  $$('.nav-item').forEach((b) => b.classList.toggle('active', b.dataset.page === page));
  $$('.page').forEach((p) => p.classList.toggle('active', p.id === `page-${page}`));
  clearGlobalNotice();
  const hash = `#/${page}${sub ? '/' + sub : ''}`;
  if (window.location.hash !== hash) window.location.hash = hash;
  if (page === 'projects') {
    if (state.projects.length) renderProjects();
    else loadProjects().catch(handleError);
  }
  if (page === 'code') {
    if (sub) selectCodeTab(sub);
    ensureCodeTabLoaded();
  }
  if (page === 'uml') {
    if (state.activeProjectId) loadProjectUml().catch(handleError);
  }
  if (page === 'semantic') {
    if (sub) selectSemanticTab(sub);
    ensureSemanticTabLoaded();
    loadDrift().catch(handleError);
  }
  if (page === 'pgmi') {
    loadPgmi().catch(handleError);
  }
  if (page === 'context') { populateContextProjects(); }
  if (page === 'system') {
    if (sub) selectSystemTab(sub);
    ensureSystemTabLoaded();
  }
  if (page === 'experiments') {
    if (sub) selectExperimentTab(sub);
    const needsLoad = !state.experiments.length;
    loadExperiments({ silent: !needsLoad }).catch(handleError);
    if (!needsLoad) {
      ensureExperimentTabLoaded();
      refreshActiveExperiment().catch(handleError);
    }
  }
}

function handleError(error) {
  const message = error && error.message ? error.message : '发生未知错误。';
  showGlobalError(message);
  toast(message, 'error');
}

/* ---------- 项目 ---------- */
function populateProjectSelects() {
  const select = $('#activeProjectSelect');
  const current = state.activeProjectId || '';
  select.innerHTML = '<option value="">未选择项目</option>' + state.projects.map((p) =>
    `<option value="${esc(p.project_id)}">${esc(p.name)}（${esc(p.project_id)}）</option>`
  ).join('');
  select.value = current;

  const contextSelect = $('#contextProject');
  contextSelect.innerHTML = '<option value="">请选择项目</option>' + state.projects.map((p) =>
    `<option value="${esc(p.project_id)}">${esc(p.name)}（${esc(p.project_id)}）</option>`
  ).join('');
  contextSelect.value = current;
}

function ensureActiveProject() {
  const stored = state.activeProjectId;
  const exists = stored && state.projects.some((p) => p.project_id === stored);
  if (exists) return;
  if (state.projects.length) {
    setActiveProject(state.projects[0].project_id, { silent: true });
  } else {
    state.activeProjectId = null;
    state.activeStatus = null;
    updateActiveProjectUi();
  }
}

function setActiveProject(projectId, options) {
  const opts = options || {};
  state.activeProjectId = projectId || null;
  state.activeStatus = null;
  try {
    if (state.activeProjectId) localStorage.setItem('workspaceConsole.activeProject', state.activeProjectId);
    else localStorage.removeItem('workspaceConsole.activeProject');
  } catch (error) { /* 本地存储不可用时忽略 */ }
  // 切换项目后清空缓存数据，避免跨项目混淆
  state.files = [];
  state.symbols = [];
  state.searchResults = [];
  state.relationsData = null;
  state.relationsObjectId = null;
  state.semanticObjects = { problem: [], goal: [], module: [], implementation: [] };
  state.semanticSearchResults = [];
  state.tags = [];
  state.annotations = [];
  state.contextPackage = null;
  updateActiveProjectUi();
  populateProjectSelects();
  renderProjects();
  populateObjectDatalist();
  if (state.activeProjectId && !opts.silent) {
    const project = state.projects.find((p) => p.project_id === state.activeProjectId);
    toast(`已将「${project ? project.name : state.activeProjectId}」设为当前项目。`);
    refreshActiveProjectStatus(true).catch(() => {});
  }
  if (!state.activeProjectId) {
    renderFiles(); renderSymbols(); renderSearchResults(); renderRelationView();
  }
}

function updateActiveProjectUi() {
  const project = state.projects.find((p) => p.project_id === state.activeProjectId);
  const select = $('#activeProjectSelect');
  if (select) select.value = state.activeProjectId || '';
  const contextSelect = $('#contextProject');
  if (contextSelect) contextSelect.value = state.activeProjectId || '';
  const button = $('[data-action="refresh-active-project"]');
  if (button) button.title = project ? `当前项目：${project.name}（${project.project_id}）` : '尚未选择当前项目';
}

async function loadProjects() {
  $('#projectsArea').innerHTML = loadingHtml('正在加载项目');
  const data = await api(projectPathlessProjects());
  state.projects = (data && data.projects) || [];
  ensureActiveProject();
  populateProjectSelects();
  renderProjects();
  const updated = $('#projectsUpdatedAt');
  if (updated) {
    updated.textContent = `最近刷新：${new Date().toLocaleTimeString('zh-CN', { hour12: false })}`;
  }
}

async function reloadProjects() {
  clearGlobalNotice();
  const button = document.querySelector('[data-action="reload-projects"]');
  if (button) button.disabled = true;
  try {
    await withBusy('正在刷新项目列表', () => loadProjects());
    toast(`项目列表已刷新，共 ${state.projects.length} 个项目。`);
  } finally {
    if (button) button.disabled = false;
  }
}

function projectPathlessProjects() { return '/api/console/projects'; }

function renderProjects() {
  const area = $('#projectsArea');
  const badge = $('#projectsCountBadge');
  if (badge) badge.textContent = `${state.projects.length} 个`;
  if (!state.projects.length) {
    area.innerHTML = emptyHtml('暂无项目', '请在上方注册第一个项目。');
    return;
  }
  const totals = state.projects.reduce((acc, project) => {
    const counts = project.counts || {};
    acc.files += Number(counts.files || 0);
    acc.symbols += Number(counts.symbols || 0);
    acc.relations += Number(counts.relations || 0);
    return acc;
  }, { files: 0, symbols: 0, relations: 0 });
  const summary = `<div class="summary-strip">
    <div class="summary-item"><span class="summary-num">${state.projects.length}</span><span class="summary-label">项目</span></div>
    <div class="summary-item"><span class="summary-num">${totals.files.toLocaleString()}</span><span class="summary-label">文件</span></div>
    <div class="summary-item"><span class="summary-num">${totals.symbols.toLocaleString()}</span><span class="summary-label">符号</span></div>
    <div class="summary-item"><span class="summary-num">${totals.relations.toLocaleString()}</span><span class="summary-label">关系</span></div>
    <div class="summary-note">只读视图：扫描、索引与语义写入都收在「写操作」里</div>
  </div>`;
  const rows = state.projects.map((project) => {
    const status = project.status || {};
    const counts = project.counts || {};
    const isActive = project.project_id === state.activeProjectId;
    const fileCount = counts.files !== undefined ? counts.files : (status.active_files !== undefined ? status.active_files : '');
    const symbolCount = counts.symbols !== undefined ? counts.symbols : '';
    const relationCount = counts.relations !== undefined ? counts.relations : '';
    const rootBadge = status.root_exists === false ? ' <span class="badge danger">根目录不存在</span>' : '';
    return `<tr class="${isActive ? 'selected' : ''}">
      <td class="mono nowrap">${esc(project.project_id)}</td>
      <td class="name-cell"><strong>${esc(project.name)}</strong>${isActive ? ' <span class="badge info">当前</span>' : ''}</td>
      <td class="mono path-cell" title="${esc(project.root_path)}">${esc(maskPath(project.root_path))}</td>
      <td class="num">${esc(fileCount)}</td>
      <td class="num">${esc(symbolCount)}</td>
      <td class="num">${esc(relationCount)}</td>
      <td class="status-cell">${statusBadge(status.index_status)}${rootBadge}<div class="tiny muted">活动 ${esc(status.active_files !== undefined ? status.active_files : '')} / 已删除 ${esc(status.deleted_files !== undefined ? status.deleted_files : '')}</div></td>
      <td class="actions-cell">
        <div class="btn-row actions-row">
            <button type="button" class="btn small ${isActive ? 'ghost' : 'primary'}" data-action="set-active-project" data-id="${esc(project.project_id)}"${isActive ? ' disabled' : ''}>${isActive ? '当前项目' : '设为当前'}</button>
            <button type="button" class="btn small ghost" data-action="refresh-project-status" data-id="${esc(project.project_id)}">刷新</button>
          </div>
          <details class="row-write">
            <summary>写入</summary>
            <div class="btn-row">
              <button type="button" class="btn small ghost" data-action="scan-project" data-id="${esc(project.project_id)}">扫描</button>
              <button type="button" class="btn small ghost" data-action="code-index" data-id="${esc(project.project_id)}">代码索引</button>
            </div>
          </details>

      </td>
    </tr>`;
  }).join('');
  area.innerHTML = summary + `<div class="table-wrap"><table class="table-projects">
    <colgroup>
      <col style="width:92px"><col style="width:200px"><col><col style="width:66px">
      <col style="width:66px"><col style="width:66px"><col style="width:124px"><col style="width:236px">
    </colgroup>
    <thead><tr>
      <th>项目 ID</th><th>名称</th><th>位置</th>
      <th class="num">文件数</th><th class="num">符号数</th><th class="num">关系数</th>
      <th>状态</th><th>操作</th>
    </tr></thead>
    <tbody>${rows}</tbody>
  </table></div>`;
}

async function refreshActiveProjectStatus(silent) {
  if (!requireActiveProject()) return;
  const data = await withBusy('正在刷新当前项目状态', () => api(projectPath(state.activeProjectId, '/status')));
  state.activeStatus = data;
  const counts = (data && data.counts) || {};
  const status = (data && data.status) || {};
  state.projects = state.projects.map((p) => {
    if (p.project_id !== state.activeProjectId) return p;
    return { ...p, status: status, counts: counts };
  });
  renderProjects();
  if (!silent) {
    toast(`当前项目状态已刷新：文件 ${counts.files !== undefined ? counts.files : ''}，符号 ${counts.symbols !== undefined ? counts.symbols : ''}，关系 ${counts.relations !== undefined ? counts.relations : ''}。`);
  }
}

async function registerProject(form) {
  const values = formValues(form);
  if (!values.name || !values.root_path) { showGlobalError('项目名称与根路径均为必填项。'); return; }
  const data = await withBusy('正在注册项目', () => api('/api/console/projects', {
    method: 'POST', body: { name: values.name, root_path: values.root_path },
  }));
  const project = data && data.project ? data.project : null;
  toast(project ? `项目「${project.name}」已注册。` : '项目已注册。');
  form.reset();
  await loadProjects();
  if (project && project.project_id) setActiveProject(project.project_id, { silent: true });
  else await refreshActiveProjectStatus(true);
}

async function scanProject(projectId) {
  const data = await withBusy('正在扫描项目文件', () => api(projectPath(projectId, '/scan'), { method: 'POST', body: {} }));
  const scan = (data && data.scan) || {};
  const parts = [];
  if (scan.added_count !== undefined) parts.push(`新增 ${scan.added_count}`);
  if (scan.changed_count !== undefined) parts.push(`变更 ${scan.changed_count}`);
  if (scan.moved_count !== undefined) parts.push(`移动 ${scan.moved_count}`);
  if (scan.deleted_count !== undefined) parts.push(`删除 ${scan.deleted_count}`);
  if (scan.warning_count) parts.push(`警告 ${scan.warning_count}`);
  toast(`扫描完成${parts.length ? '：' + parts.join('，') : ''}。`, scan.status === 'failed' ? 'error' : 'ok');
  await loadProjects();
  if (projectId === state.activeProjectId) await refreshActiveProjectStatus(true);
}

async function codeIndexProject(projectId) {
  const data = await withBusy('正在建立代码符号与关系索引', () => api(projectPath(projectId, '/code'), { method: 'POST', body: {} }));
  const index = (data && data.index) || {};
  const parts = Object.entries(index).filter(([, v]) => typeof v === 'number').map(([k, v]) => `${labelOf(k)} ${v}`);
  toast(`代码索引完成${parts.length ? '：' + parts.join('，') : ''}。`);
  await loadProjects();
  if (projectId === state.activeProjectId) await refreshActiveProjectStatus(true);
}

function formValues(form) {
  const values = {};
  new FormData(form).forEach((value, key) => { values[key] = typeof value === 'string' ? value.trim() : value; });
  return values;
}

/* ---------- 代码浏览：对象数据源 ---------- */
function populateObjectDatalist() {
  const options = [
    ...state.files.map((f) => ({ id: f.file_id, label: `${f.file_id}（文件）${f.current_path || ''}` })),
    ...state.symbols.map((s) => ({ id: s.symbol_id, label: `${s.symbol_id}（符号）${s.qualified_name || s.name || ''}` })),
  ];
  if (state.relationsObjectId && !options.some((o) => o.id === state.relationsObjectId)) {
    options.unshift({ id: state.relationsObjectId, label: state.relationsObjectId });
  }
  $('#relationObjectList').innerHTML = options.map((o) => `<option value="${esc(o.id)}">${esc(o.label)}</option>`).join('');
  $('#relationQuickSelect').innerHTML = '<option value="">请选择对象</option>' + options.map((o) =>
    `<option value="${esc(o.id)}">${esc(o.label)}</option>`
  ).join('');
}

/* ---------- 代码浏览：搜索 ---------- */
async function runSearch(query, mode, limit) {
  if (!requireActiveProject()) return;
  $('#searchResultsArea').innerHTML = loadingHtml('正在搜索索引');
  const params = new URLSearchParams({ query: query, mode: mode || 'text', limit: String(limit || 20) });
  const data = await api(projectPath(state.activeProjectId, `/search?${params.toString()}`));
  state.searchResults = (data && data.results) || [];
  renderSearchResults();
}

function renderSearchResults() {
  const area = $('#searchResultsArea');
  if (!state.searchResults.length) {
    area.innerHTML = emptyHtml('没有匹配结果', '请调整查询内容或搜索模式后重试。');
    return;
  }
  const rows = state.searchResults.map((result) => {
    const summary = result.summary || result.reason
      || [result.name, result.language ? `语言：${result.language}` : ''].filter(Boolean).join('　');
    return {
      __action: 'open-object', __actionId: result.id || result.object_id || '',
      score: `<span class="tokens">${formatScore(result.score)}</span>`,
      path: `<span class="mono break">${esc(result.path || '')}</span>`,
      kind: `<span class="pill">${esc(kindLabel(result.kind || result.object_type))}</span>`,
      id: `<span class="mono">${esc(result.id || result.object_id || '')}</span>`,
      summary: summary ? esc(summary) : '',
    };
  });
  area.innerHTML = tableHtml([
    { key: 'score', label: '得分', cls: 'num' },
    { key: 'path', label: '路径' },
    { key: 'kind', label: '类型' },
    { key: 'id', label: '对象 ID', cls: 'mono' },
    { key: 'summary', label: '摘要' },
  ], rows);
}

/* ---------- 代码浏览：文件 ---------- */
async function loadFiles() {
  if (!requireActiveProject()) return;
  $('#filesArea').innerHTML = loadingHtml('正在加载文件');
  const query = state.showDeleted ? '?include_deleted=1' : '';
  const data = await api(projectPath(state.activeProjectId, `/files${query}`));
  state.files = (data && data.files) || [];
  renderFiles();
  populateObjectDatalist();
}

function renderFiles() {
  const area = $('#filesArea');
  if (!area) return;
  if (!state.activeProjectId) { area.innerHTML = emptyHtml('尚未选择项目', '请先在「项目」页选择当前项目。'); return; }
  const filter = state.fileFilter.trim().toLowerCase();
  const files = filter ? state.files.filter((f) => String(f.current_path || '').toLowerCase().includes(filter)) : state.files;
  if (!files.length) {
    area.innerHTML = state.files.length
      ? emptyHtml('没有匹配的文件', '请调整路径过滤关键字。')
      : emptyHtml('暂无文件', '请先执行项目扫描，或点击「刷新文件」。');
    return;
  }
  const rows = files.map((file) => ({
    __action: 'open-object', __actionId: file.file_id,
    file_id: `<span class="mono">${esc(file.file_id)}</span>`,
    path: `<span class="mono break">${esc(file.current_path || '')}</span>`,
    language: esc(file.language || ''),
    size: formatBytes(file.size),
    status: statusBadge(file.status),
  }));
  area.innerHTML = tableHtml([
    { key: 'file_id', label: '文件 ID' },
    { key: 'path', label: '路径' },
    { key: 'language', label: '语言' },
    { key: 'size', label: '大小', cls: 'num' },
    { key: 'status', label: '状态' },
  ], rows) + `<div class="tiny muted" style="margin-top:6px;">共 ${files.length} 个文件，点击任意行查看详情。</div>`;
}

/* ---------- 代码浏览：符号 ---------- */
async function loadSymbols(query, limit) {
  if (!requireActiveProject()) return;
  $('#symbolsArea').innerHTML = loadingHtml('正在加载符号');
  const params = new URLSearchParams();
  if (query) params.set('query', query);
  if (limit) params.set('limit', String(limit));
  const suffix = params.toString() ? `?${params.toString()}` : '';
  const data = await api(projectPath(state.activeProjectId, `/symbols${suffix}`));
  state.symbols = (data && data.symbols) || [];
  renderSymbols();
  populateObjectDatalist();
}

function renderSymbols() {
  const area = $('#symbolsArea');
  if (!area) return;
  if (!state.activeProjectId) { area.innerHTML = emptyHtml('尚未选择项目', '请先在「项目」页选择当前项目。'); return; }
  if (!state.symbols.length) {
    area.innerHTML = emptyHtml('暂无符号', '请先执行「代码索引」，或调整符号查询条件。');
    return;
  }
  const rows = state.symbols.map((symbol) => ({
    __action: 'open-object', __actionId: symbol.symbol_id,
    symbol_id: `<span class="mono">${esc(symbol.symbol_id)}</span>`,
    name: `<strong>${esc(symbol.name || '')}</strong>`,
    qualified_name: `<span class="mono break">${esc(symbol.qualified_name || '')}</span>`,
    kind: `<span class="pill">${esc(kindLabel(symbol.kind))}</span>`,
    file_id: `<span class="mono">${esc(symbol.file_id || '')}</span>`,
    position: symbol.start_line !== undefined ? `第 ${esc(symbol.start_line)}${esc(symbol.end_line)} 行` : '',
  }));
  area.innerHTML = tableHtml([
    { key: 'symbol_id', label: '符号 ID' },
    { key: 'name', label: '名称' },
    { key: 'qualified_name', label: '限定名' },
    { key: 'kind', label: '类型' },
    { key: 'file_id', label: '文件 ID' },
    { key: 'position', label: '位置' },
  ], rows) + `<div class="tiny muted" style="margin-top:6px;">共 ${state.symbols.length} 个符号，点击任意行查看详情。</div>`;
}

/* ---------- 代码浏览：关系 ---------- */

async function loadRelationView(objectId) {
  if (!requireActiveProject()) return;
  if (!objectId) { showGlobalError('请输入对象 ID。'); return; }
  state.relationsObjectId = objectId;
  $('#relationsArea').innerHTML = loadingHtml('正在读取关系');
  const data = await api(objectPath(objectId));
  state.relationsData = data;
  renderRelationView();
}

function renderRelationView() {
  const area = $('#relationsArea');
  if (!area) return;
  if (!state.relationsData) {
    area.innerHTML = emptyHtml('尚未查询关系', '输入对象 ID 后点击「查询关系」。');
    return;
  }
  const data = state.relationsData;
  const obj = data.object || {};
  const focusId = state.relationsObjectId;
  const title = obj.name || obj.current_path || obj.qualified_name || focusId;
  area.innerHTML = `
    <div class="sem-item" style="margin-bottom:12px;">
      <div class="sem-head">
        <span class="pill">${esc(kindLabel(obj.kind))}</span>
        <span class="mono">${esc(focusId)}</span>
        <span class="sem-title">${esc(title)}</span>
      </div>
      <div class="btn-row">
        <button type="button" class="btn small ghost" data-action="open-object" data-id="${esc(focusId)}">查看完整详情</button>
      </div>
    </div>
    ${renderRelationSection(data.relations || [], focusId)}`;
}

function renderRelationSection(relations, focusId) {
  if (!relations.length) return emptyHtml('暂无关系', '当前对象在索引中没有关系记录。');
  const groups = {};
  relations.forEach((relation) => {
    const key = relation.relation_type || 'other';
    if (!groups[key]) groups[key] = [];
    groups[key].push(relation);
  });
  return Object.entries(groups).map(([type, list]) => {
    const items = list.map((relation) => {
      const outbound = relation.source_id === focusId;
      const otherType = outbound ? relation.target_type : relation.source_type;
      const otherId = outbound ? relation.target_id : relation.source_id;
      const direction = outbound ? '出向' : '入向';
      const confidence = relation.confidence !== undefined && relation.confidence !== null
        ? `<span class="pill">置信度 ${esc(formatScore(relation.confidence, 2))}</span>` : '';
      return `<div class="rel-item">
        <span class="badge info">${esc(direction)}</span>
        <span class="mono">${esc(relation.source_type)}:${esc(relation.source_id)}</span>
        <span class="arrow"></span>
        <span class="mono">${esc(relation.target_type)}:${esc(relation.target_id)}</span>
        ${confidence}
        <button type="button" class="btn small ghost" data-action="open-object" data-id="${esc(otherId)}">查看 ${esc(kindLabel(otherType))}</button>
      </div>`;
    }).join('');
    return `<div class="rel-group"><h4>${esc(relationLabel(type))} <span class="badge">${list.length}</span></h4><div class="rel-list">${items}</div></div>`;
  }).join('');
}

/* ---------- 对象详情 ---------- */
async function openObjectDetail(objectId) {
  if (!requireActiveProject()) return;
  openModal('objectModal');
  $('#objectModalTitle').textContent = `对象详情：${objectId}`;
  $('#objectModalBody').innerHTML = loadingHtml('正在通过上下文网关读取对象');
  try {
    const data = await api(objectPath(objectId));
    renderObjectDetail(data, objectId);
  } catch (error) {
    handleError(error);
    $('#objectModalBody').innerHTML = noticeHtml('error', error.message || '读取对象详情失败。');
  }
}

function renderObjectDetail(data, requestedId) {
  const obj = data.object || data.describe || {};
  const relations = data.relations || [];
  const symbols = data.symbols || [];
  const content = data.content || null;
  const semantic = data.semantic || null;
  const kind = obj.kind || (obj.symbol_id ? 'symbol' : 'file');
  const objectId = obj.file_id || obj.symbol_id || requestedId;

  let engineering = [];
  if (kind === 'file') {
    engineering = [
      ['对象 ID', `<span class="mono">${esc(objectId)}</span>`],
      ['类型', esc(kindLabel('file'))],
      ['路径', `<span class="mono break">${esc(obj.current_path || '')}</span>`],
      ['文件名', esc(obj.file_name || '')],
      ['语言', esc(obj.language || '')],
      ['大小', formatBytes(obj.size)],
      ['内容哈希', `<span class="mono" title="${esc(obj.content_hash || '')}">${esc(shortHash(obj.content_hash))}</span>`],
      ['状态', statusBadge(obj.status)],
      ['项目 ID', `<span class="mono">${esc(obj.project_id || state.activeProjectId)}</span>`],
      ['修改时间', formatTime(obj.modified_time_ns)],
      ['首次出现', formatTime(obj.first_seen_at)],
      ['最后出现', formatTime(obj.last_seen_at)],
    ];
  } else {
    engineering = [
      ['对象 ID', `<span class="mono">${esc(objectId)}</span>`],
      ['类型', esc(kindLabel(kind))],
      ['名称', esc(obj.name || '')],
      ['限定名', `<span class="mono break">${esc(obj.qualified_name || '')}</span>`],
      ['符号类型', esc(kindLabel(obj.kind))],
      ['语言', esc(obj.language || '')],
      ['文件 ID', `<span class="mono">${esc(obj.file_id || '')}</span>`],
      ['位置', obj.start_line !== undefined ? `第 ${esc(obj.start_line)}${esc(obj.end_line)} 行` : ''],
      ['签名', `<span class="mono break">${esc(obj.signature || '')}</span>`],
      ['文档字符串', esc(obj.docstring || '')],
      ['项目 ID', `<span class="mono">${esc(obj.project_id || state.activeProjectId)}</span>`],
    ];
  }

  const contentHtml = (() => {
    if (!content) return emptyHtml('没有可读取的内容', '内容可能为空、不可用或已被网关限制。');
    if (typeof content === 'string') return `<pre class="code">${esc(content)}</pre>`;
    const text = content.content === undefined || content.content === null ? '' : String(content.content);
    const meta = `<div class="tiny muted" style="margin-bottom:6px;">路径：<span class="mono">${esc(content.path || '')}</span>　Token 估算：${esc(content.tokens !== undefined ? content.tokens : '')}　读取类型：${esc(kindLabel(content.kind || ''))}</div>`;
    if (!text) return meta + emptyHtml('没有可读取的内容', '该对象没有文本内容。');
    return meta + `<pre class="code">${esc(text)}</pre>`;
  })();

  $('#objectModalBody').innerHTML = `
    <div class="detail-section">
      <h3>工程信息</h3>
      ${kvHtml(engineering)}
    </div>
    <div class="detail-section">
      <h3>符号 <span class="badge">${symbols.length}</span></h3>
      ${renderSymbolSection(symbols, objectId)}
    </div>
    <div class="detail-section">
      <h3>关系 <span class="badge">${relations.length}</span></h3>
      ${renderRelationSection(relations, objectId)}
    </div>
    <div class="detail-section">
      <h3>内容</h3>
      ${contentHtml}
    </div>
    <div class="detail-section">
      <h3>语义信息</h3>
      ${renderSemanticSection(semantic)}
    </div>`;
}

function renderSymbolSection(symbols, currentId) {
  if (!symbols.length) return emptyHtml('未索引到符号', '当前对象没有可展示的类、函数或方法。');
  const groups = {};
  symbols.forEach((symbol) => {
    const key = symbol.kind || 'other';
    if (!groups[key]) groups[key] = [];
    groups[key].push(symbol);
  });
  return Object.entries(groups).map(([kind, list]) => {
    const items = list.map((symbol) => {
      const meta = [];
      if (symbol.start_line !== undefined) meta.push(`第 ${esc(symbol.start_line)}${esc(symbol.end_line)} 行`);
      if (symbol.language) meta.push(esc(symbol.language));
      return `<div class="sem-item">
        <div class="sem-head">
          <span class="sem-title mono">${esc(symbol.name || symbol.qualified_name || symbol.symbol_id)}</span>
          <span class="pill">${esc(kindLabel(symbol.kind))}</span>
          ${meta.length ? `<span class="pill">${meta.join('　')}</span>` : ''}
          ${symbol.symbol_id && symbol.symbol_id !== currentId ? `<button type="button" class="btn small ghost" data-action="open-object" data-id="${esc(symbol.symbol_id)}">查看符号详情</button>` : ''}
        </div>
        ${symbol.qualified_name ? `<div class="sem-body mono break">${esc(symbol.qualified_name)}</div>` : ''}
        ${symbol.signature ? `<div class="sem-body mono break">${esc(symbol.signature)}</div>` : ''}
        ${symbol.docstring ? `<div class="sem-body">${esc(symbol.docstring)}</div>` : ''}
      </div>`;
    }).join('');
    return `<div class="rel-group"><h4>${esc(kindLabel(kind))} <span class="badge">${list.length}</span></h4><div class="sem-list">${items}</div></div>`;
  }).join('');
}

function renderSemanticSection(semantic) {
  if (!semantic) return emptyHtml('暂无语义信息', '当实现与语义层连接后，这里会显示标签、注释与模块含义。');
  let html = '';
  const implementations = semantic.implementations || [];
  implementations.forEach((impl) => {
    const tags = impl.tags || [];
    const annotations = impl.annotations || [];
    const history = impl.history || [];
    const relations = impl.relations || [];
    html += `<div class="sem-item" style="margin-bottom:10px;">
      <div class="sem-head">
        <span class="pill">实现</span>
        <span class="mono">${esc(impl.implementation_id || '')}</span>
        ${statusBadge(impl.state)}
        ${impl.review_required ? '<span class="badge warn">需要审查</span>' : ''}
      </div>
      ${kvHtml([
        ['引用类型', esc(kindLabel(impl.reference_type))],
        ['引用 ID', `<span class="mono">${esc(impl.reference_id || '')}</span>`],
        ['实际含义', esc(impl.observed_meaning || '')],
        ['来源', esc(provenanceLabel(impl.provenance))],
      ])}
      ${tags.length ? `<div style="margin-top:8px;"><strong>标签</strong>${renderTagCards(tags, false)}</div>` : ''}
      ${annotations.length ? `<div style="margin-top:8px;"><strong>注释</strong>${renderAnnotationCards(annotations, false)}</div>` : ''}
      ${relations.length ? `<div style="margin-top:8px;">${renderSemanticRelations(relations, impl.implementation_id)}</div>` : ''}
      ${history.length ? `<div style="margin-top:8px;"><strong>语义历史</strong>${renderHistoryCards(history)}</div>` : ''}
    </div>`;
  });
  const meanings = semantic.module_meanings || [];
  if (meanings.length) {
    html += `<div class="detail-section"><h3>模块含义</h3>${meanings.map(renderModuleMeaningSummary).join('')}</div>`;
  }
  if (!html) return emptyHtml('暂无语义信息', '未找到与当前对象关联的语义对象。');
  return html;
}

function renderModuleMeaningSummary(meaning) {
  const data = meaning || {};
  const module = data.module || {};
  const primary = data.primary_goal || {};
  const goals = data.goals || [];
  const tags = data.tags || [];
  const annotations = data.annotations || [];
  const history = data.history || [];
  const problemChain = data.problem_chain || {};
  const problems = Array.isArray(problemChain) ? problemChain : (problemChain.problems || []);
  const goalText = goals.map((goal) => goal.title || goal.goal_id || '').filter(Boolean).join('；');
  const problemText = problems.map((problem) => problem.title || problem.problem_id || '').filter(Boolean).join('；');
  const annotationText = annotations.map((item) => item.meaning || '').filter(Boolean).join('；');
  return `<div class="sem-item" style="margin-bottom:8px;">
    <div class="sem-head">
      <span class="sem-title">${esc(module.name || module.module_id || '未命名模块')}</span>
      ${data.review_required ? '<span class="badge warn">需要审查</span>' : ''}
      <button type="button" class="btn small ghost" data-action="open-semantic" data-type="module" data-id="${esc(module.module_id || '')}">查看完整语义详情</button>
    </div>
    <div class="sem-body">主要目标：${esc(primary.title || '')}</div>
    <div class="sem-body">职责：${esc(module.function || module.description || '')}</div>
    ${goalText ? `<div class="sem-body">目标：${esc(goalText)}</div>` : ''}
    ${problemText ? `<div class="sem-body">问题：${esc(problemText)}</div>` : ''}
    ${tags.length ? `<div class="sem-body">标签：${tags.map((t) => `<span class="pill">${esc(t.tag || t)}</span>`).join(' ')}</div>` : ''}
    ${annotationText ? `<div class="sem-body">注释：${esc(annotationText)}</div>` : ''}
    ${history.length ? `<div class="sem-body">语义历史：${history.length} 条</div>` : ''}
  </div>`;
}

function renderTagCards(tags, editable) {
  if (!tags.length) return emptyHtml('暂无标签', '尚未为当前对象添加标签。');
  return `<div class="sem-list">${tags.map((tag) => `<div class="sem-item">
    <div class="sem-head">
      <span class="badge info">${esc(tag.tag || '')}</span>
      <span class="pill">${esc(provenanceLabel(tag.provenance))}</span>
      ${(tag.actor || tag.created_by) ? `<span class="tiny muted">操作者：${esc(tag.actor || tag.created_by)}</span>` : ''}
      ${tag.tag_id !== undefined && editable ? `<details class="row-write"><summary>写操作：编辑标签</summary><button type="button" class="btn small ghost" data-action="edit-tag" data-id="${esc(tag.tag_id)}">编辑标签</button></details>` : ''}
    </div>
    <div class="sem-body">依据：${esc(tag.rationale || '')}</div>
    ${tag.state ? `<div class="tiny muted">状态：${esc(statusLabel(tag.state))}</div>` : ''}
  </div>`).join('')}</div>`;
}

function renderAnnotationCards(annotations, editable) {
  if (!annotations.length) return emptyHtml('暂无注释', '尚未为当前对象添加注释。');
  return `<div class="sem-list">${annotations.map((item) => `<div class="sem-item">
    <div class="sem-head">
      <span class="mono">${esc(item.annotation_id !== undefined ? `注释 ${item.annotation_id}` : '注释')}</span>
      <span class="pill">${esc(provenanceLabel(item.provenance))}</span>
      ${(item.actor || item.created_by) ? `<span class="tiny muted">操作者：${esc(item.actor || item.created_by)}</span>` : ''}
      ${(item.review_required || (item.state && item.state !== 'active')) ? '<span class="badge warn">需要审查</span>' : ''}
      ${item.annotation_id !== undefined && editable ? `<details class="row-write"><summary>写操作：编辑注释</summary><button type="button" class="btn small ghost" data-action="edit-annotation" data-id="${esc(item.annotation_id)}">编辑注释</button></details>` : ''}
    </div>
    <div class="sem-body">含义：${esc(item.meaning || '')}</div>
    <div class="sem-body">依据：${esc(item.rationale || '')}</div>
    ${(item.reason_trigger || item.trigger) ? `<div class="tiny muted">触发条件：${esc(item.reason_trigger || item.trigger)}</div>` : ''}
    ${(item.reason_gap || item.gap) ? `<div class="tiny muted">缺口：${esc(item.reason_gap || item.gap)}</div>` : ''}
    ${(item.reason_response || item.response) ? `<div class="tiny muted">响应：${esc(item.reason_response || item.response)}</div>` : ''}
  </div>`).join('')}</div>`;
}

function renderHistoryCards(history) {
  if (!history.length) return emptyHtml('暂无历史', '尚无语义历史记录。');
  return `<div class="sem-list">${history.map((item) => `<div class="sem-item">
    <div class="sem-head">
      <span class="pill">版本 ${esc(item.version !== undefined ? item.version : '')}</span>
      <span class="badge info">${esc(item.event_type || '事件')}</span>
      <span class="tiny muted">${esc(item.provenance ? provenanceLabel(item.provenance) : '')} ${esc(item.actor || '')}</span>
    </div>
    <div class="tiny muted">${esc(formatTime(item.created_at))}</div>
    ${item.snapshot ? `<details class="raw" style="margin-top:6px;"><summary>查看快照</summary><div class="raw-body"><pre class="json">${esc(typeof item.snapshot === 'string' ? item.snapshot : JSON.stringify(item.snapshot, null, 2))}</pre></div></details>` : ''}
  </div>`).join('')}</div>`;
}

function renderSemanticRelations(relations, focusId) {
  if (!relations.length) return emptyHtml('暂无语义关系', '当前对象没有语义关系记录。');
  return `<div class="rel-list">${relations.map((relation) => `<div class="rel-item">
    <span class="badge info">${esc(relationLabel(relation.relation_type))}</span>
    <span class="mono">${esc(relation.source_type)}:${esc(relation.source_id)}</span>
    <span class="arrow"></span>
    <span class="mono">${esc(relation.target_type)}:${esc(relation.target_id)}</span>
    ${relation.rationale ? `<span class="tiny muted">依据：${esc(relation.rationale)}</span>` : ''}
  </div>`).join('')}</div>`;
}

/* ---------- 语义：通用加载 ---------- */
function normalizeSemanticObject(item) {
  const data = item && item.data && typeof item.data === 'object' ? item.data : (item || {});
  const objectType = item.object_type || item.type || data.object_type || '';
  const objectId = item.object_id || item.id || data.object_id
    || data.problem_id || data.goal_id || data.module_id || data.implementation_id || '';
  return { object_type: objectType, object_id: objectId, data };
}

function semTitle(type, data) {
  if (type === 'problem') return data.title || data.definition || '未命名问题';
  if (type === 'goal') return data.title || '未命名目标';
  if (type === 'module') return data.name || '未命名模块';
  if (type === 'implementation') return data.observed_meaning || data.implementation_id || '未命名实现';
  return data.title || data.name || '未命名对象';
}

async function loadSemanticObjects(type) {
  if (!requireActiveProject()) return;
  const areaId = { problem: '#problemListArea', goal: '#goalListArea', module: '#moduleListArea' }[type];
  if (!areaId) return;
  $(areaId).innerHTML = loadingHtml('正在加载语义对象');
  const data = await api(projectPath(state.activeProjectId, `/semantic/objects?type=${encodeURIComponent(type)}`));
  state.semanticObjects[type] = (data && data.objects) || [];
  renderSemanticObjects(type);
  populateSemanticDatalist();
}

function renderSemanticObjects(type) {
  const areaId = { problem: '#problemListArea', goal: '#goalListArea', module: '#moduleListArea' }[type];
  const area = $(areaId);
  if (!area) return;
  const objects = state.semanticObjects[type] || [];
  if (!objects.length) {
    area.innerHTML = emptyHtml('暂无数据', `当前项目还没有${objectTypeLabel(type)}。可在右侧表单中创建。`);
    return;
  }
  if (type === 'problem') {
    const rows = objects.map((raw) => {
      const { object_id, data } = normalizeSemanticObject(raw);
      return {
        object_id: `<span class="mono">${esc(object_id)}</span>`,
        title: `<strong>${esc(data.title || '')}</strong>`,
        definition: `<span class="break">${esc(data.definition || '')}</span>`,
        state: statusBadge(data.state),
        provenance: esc(provenanceLabel(data.provenance)),
        action: `<button type="button" class="btn small ghost" data-action="open-semantic" data-type="problem" data-id="${esc(object_id)}">查看链路</button>`,
      };
    });
    area.innerHTML = tableHtml([
      { key: 'object_id', label: '问题 ID' }, { key: 'title', label: '标题' },
      { key: 'definition', label: '定义' }, { key: 'state', label: '状态' },
      { key: 'provenance', label: '来源' }, { key: 'action', label: '操作' },
    ], rows);
  } else if (type === 'goal') {
    const rows = objects.map((raw) => {
      const { object_id, data } = normalizeSemanticObject(raw);
      return {
        object_id: `<span class="mono">${esc(object_id)}</span>`,
        title: `<strong>${esc(data.title || '')}</strong>`,
        description: `<span class="break">${esc(data.description || '')}</span>`,
        state: statusBadge(data.state),
        provenance: esc(provenanceLabel(data.provenance)),
        action: `<button type="button" class="btn small ghost" data-action="open-semantic" data-type="goal" data-id="${esc(object_id)}">查看实现模块</button>`,
      };
    });
    area.innerHTML = tableHtml([
      { key: 'object_id', label: '目标 ID' }, { key: 'title', label: '标题' },
      { key: 'description', label: '描述' }, { key: 'state', label: '状态' },
      { key: 'provenance', label: '来源' }, { key: 'action', label: '操作' },
    ], rows);
  } else if (type === 'module') {
    const rows = objects.map((raw) => {
      const { object_id, data } = normalizeSemanticObject(raw);
      return {
        object_id: `<span class="mono">${esc(object_id)}</span>`,
        name: `<strong>${esc(data.name || '')}</strong>`,
        function: `<span class="break">${esc(data.function || data.description || '')}</span>`,
        primary_goal_id: `<span class="mono">${esc(data.primary_goal_id || '')}</span>`,
        state: statusBadge(data.state),
        action: `<button type="button" class="btn small ghost" data-action="open-semantic" data-type="module" data-id="${esc(object_id)}">查看语义详情</button>`,
      };
    });
    area.innerHTML = tableHtml([
      { key: 'object_id', label: '模块 ID' }, { key: 'name', label: '名称' },
      { key: 'function', label: '职责' }, { key: 'primary_goal_id', label: '主要目标' },
      { key: 'state', label: '状态' }, { key: 'action', label: '操作' },
    ], rows);
  }
}

function populateSemanticDatalist() {
  const all = [
    ...(state.semanticObjects.problem || []).map((o) => normalizeSemanticObject(o)),
    ...(state.semanticObjects.goal || []).map((o) => normalizeSemanticObject(o)),
    ...(state.semanticObjects.module || []).map((o) => normalizeSemanticObject(o)),
    ...(state.semanticObjects.implementation || []).map((o) => normalizeSemanticObject(o)),
  ].filter((o) => o.object_id);
  $('#semanticObjectIdList').innerHTML = all.map((o) =>
    `<option value="${esc(o.object_id)}">${esc(objectTypeLabel(o.object_type))}：${esc(semTitle(o.object_type, o.data))}</option>`
  ).join('');
  $('#goalIdList').innerHTML = (state.semanticObjects.goal || []).map((raw) => {
    const o = normalizeSemanticObject(raw);
    return `<option value="${esc(o.object_id)}">${esc(o.data.title || o.object_id)}</option>`;
  }).join('');
}

/* ---------- 语义：搜索与漂移 ---------- */
async function runSemanticSearch(query, limit) {
  if (!requireActiveProject()) return;
  $('#semanticSearchArea').innerHTML = loadingHtml('正在搜索语义对象');
  const params = new URLSearchParams({ query: query, limit: String(limit || 20) });
  const data = await api(projectPath(state.activeProjectId, `/semantic/search?${params.toString()}`));
  state.semanticSearchResults = (data && data.results) || [];
  renderSemanticSearch();
}

function renderSemanticSearch() {
  const area = $('#semanticSearchArea');
  if (!state.semanticSearchResults.length) {
    area.innerHTML = emptyHtml('没有匹配结果', '请调整语义查询内容后重试。');
    return;
  }
  const rows = state.semanticSearchResults.map((hit) => ({
    __action: 'open-semantic', __actionId: hit.object_id || '',
    __actionType: hit.object_type || '',
    type: `<span class="pill">${esc(objectTypeLabel(hit.object_type))}</span>`,
    object_id: `<span class="mono">${esc(hit.object_id || '')}</span>`,
    title: `<strong>${esc(hit.title || '')}</strong>`,
    score: `<span class="tokens">${formatScore(hit.score)}</span>`,
    reason: esc(hit.reason || ''),
    snippet: `<span class="break">${esc(hit.snippet || '')}</span>`,
  }));
  area.innerHTML = tableHtml([
    { key: 'type', label: '类型' }, { key: 'object_id', label: '对象 ID' },
    { key: 'title', label: '标题' }, { key: 'score', label: '得分', cls: 'num' },
    { key: 'reason', label: '原因' }, { key: 'snippet', label: '摘要' },
  ], rows);

}

async function loadDrift() {
  if (!state.activeProjectId) {
    $('#driftArea').innerHTML = emptyHtml('尚未选择项目', '请先在「项目」页选择当前项目。');
    $('#driftBadge').textContent = '需要审查 0 项';
    return;
  }
  $('#driftArea').innerHTML = loadingHtml('正在加载语义漂移');
  const data = await api(projectPath(state.activeProjectId, '/semantic/drift'));
  state.drift = (data && data.drift) || [];
  renderDrift();
}

// ----------------------------------------------------------------------
// PGMI 协作（人机共同查看）
// ----------------------------------------------------------------------
function provenanceBadge(value) {
  const map = {
    Human: ['ok', '人类确认'],
    AI: ['info', 'AI 提出'],
    System: ['muted', '系统派生'],
  };
  const entry = map[value] || ['muted', value || '未知'];
  return `<span class="badge ${entry[0]}">${esc(entry[1])}</span>`;
}

async function loadPgmi() {
  if (!state.activeProjectId && state.projects.length) {
    // 修复：首次进入 PGMI 时没有当前项目就直接空转；自动选第一个项目。
    const first = state.projects[0].project_id;
    state.activeProjectId = first;
    try { localStorage.setItem('workspaceConsole.activeProject', first); } catch (error) { /* 忽略 */ }
    const select = $('#activeProjectSelect');
    if (select) select.value = first;
  }
  if (!state.activeProjectId) {
    $('#pgmiTree').innerHTML = emptyHtml('没有当前项目', '请先在「项目」页把某个项目设为当前项目。');
    return;
  }
  const data = await withBusy('正在加载 PGMI', () => api(projectPath(state.activeProjectId, '/pgmi')));
  state.pgmiData = data;
  renderPgmi(data);
}

function renderPgmiTree(data) {
  const tree = $('#pgmiTree');
  const goals = data.goals || [];
  const modules = data.modules || [];
  const byGoal = new Map();
  const orphans = [];
  modules.forEach((module) => {
    const ids = module.goal_ids || [];
    if (!ids.length) orphans.push(module);
    ids.forEach((gid) => {
      if (!byGoal.has(gid)) byGoal.set(gid, []);
      byGoal.get(gid).push(module);
    });
  });

  const evidence = (module) => (module.implementations || []).map((item) => {
    const drift = (item.drift || []).length
      ? ` · <span class="badge warn">待审漂移 ${(item.drift || []).length}</span>` : '';
    return `<div class="mono tiny">证据 ${esc(item.path || '(缺失)')} · ${esc(item.file_status || '')}${drift}</div>`;
  }).join('');

  const moduleNode = (module) => `<details class="tree-node module">
      <summary><span class="badge info">模块</span> <strong>${esc(module.name || module.module_id)}</strong>
        <span class="tiny muted">${esc(module.function || '')}</span></summary>
      ${evidence(module) || '<div class="tiny warn">该模块没有绑定实现</div>'}
      <div class="tiny muted">归属：${esc(module.owner || '未记录')} · 标签：${(module.tags || []).map(esc).join('、') || '无'}</div>
    </details>`;

  let html = data.problem
    ? `<div class="tree-problem"><span class="badge ok">问题</span> <strong>${esc(data.problem.title || data.problem.problem_id)}</strong>
        <span class="tiny muted">${esc(data.problem.description || '')}</span></div>`
    : '';

  html += goals.map((goal) => {
    const mods = byGoal.get(goal.goal_id) || [];
    return `<details class="tree-node goal" open>
      <summary><span class="badge">目标</span> <strong>${esc(goal.title || goal.goal_id)}</strong>
        <span class="tiny muted">${mods.length} 个模块</span></summary>
      <div class="tiny muted" style="margin:4px 0 8px;">${esc(goal.description || '')}</div>
      ${mods.map(moduleNode).join('') || '<div class="tiny warn">该目标还没有模块</div>'}
    </details>`;
  }).join('');

  if (orphans.length) {
    html += `<details class="tree-node orphan"><summary><span class="badge warn">未挂目标</span> ${orphans.length} 个模块</summary>
      ${orphans.map(moduleNode).join('')}</details>`;
  }
  tree.innerHTML = html || emptyHtml('还没有语义对象', '先在「语义」页创建 Goal / Module。');
}

function renderPgmi(data) {  const summary = data.summary || {};
  const badge = $('#pgmiSummaryBadge');
  const pending = summary.pending_drift || 0;
  badge.textContent = pending ? `待审 ${pending}` : '已加载';
  badge.className = pending ? 'badge warn' : 'badge ok';

  const byProvenance = summary.by_provenance || {};
  const parts = Object.entries(byProvenance).map(([key, count]) => `${esc(key)} ${count}`);
  $('#pgmiSummary').innerHTML = [
    `目标 ${summary.goals || 0}`,
    `模块 ${summary.modules || 0}`,
    `实现 ${summary.implementations || 0}`,
    `无证据模块 ${summary.modules_without_evidence || 0}`,
    `未绑定实现 ${summary.unbound_implementations || 0}`,
    `待审漂移 ${pending}`,
    parts.length ? `归属：${parts.join(' / ')}` : '',
  ].filter(Boolean).map((line) => `<span class="mono tiny">${line}</span>`).join(' · ');

  const tree = $('#pgmiTree');
  const modules = data.modules || [];
  if (!modules.length && !(data.goals || []).length) {
    tree.innerHTML = emptyHtml('还没有语义对象', '先在「语义」页创建 Goal / Module，或让 Agent 通过 Workspace 写入。');
    return;
  }

  if (state.pgmiView === 'tree') { renderPgmiTree(data); return; }

  const problemHtml = data.problem
    ? `<div class="sem-item">
         <div class="sem-head">
           <span class="mono">${esc(data.problem.problem_id)}</span>
           ${provenanceBadge(data.problem.provenance)}
           <strong>${esc(data.problem.title || '')}</strong>
           <span class="tiny muted">所有者：${esc(data.problem.owner || '未记录')}</span>
         </div>
         <div class="sem-body">${esc(data.problem.description || '')}</div>
       </div>`
    : '';

  const goalHtml = (data.goals || []).map((goal) => `
    <div class="sem-item">
      <div class="sem-head">
        <span class="mono">${esc(goal.goal_id)}</span>
        ${provenanceBadge(goal.provenance)}
        <strong>${esc(goal.title || '')}</strong>
        <span class="tiny muted">所有者：${esc(goal.owner || '未记录')}</span>
      </div>
      <div class="sem-body">${esc(goal.description || '')}</div>
    </div>`).join('');

  const moduleHtml = modules.map((module) => {
    const tags = (module.tags || []).map((tag) => `<span class="badge info">${esc(tag)}</span>`).join(' ');
    const annotations = (module.annotations || []).map((text) => `<div class="sem-body">注释：${esc(text)}</div>`).join('');
    const evidence = (module.implementations || []).map((item) => {
      const drift = (item.drift || []).length
        ? `<span class="badge warn">待审漂移 ${(item.drift || []).length}</span>` : '';
      return `<div class="mono tiny">证据 ${esc(item.path || '(缺失)')} · ${esc(item.file_status || '')} · hash ${esc(item.content_hash || '—')} ${drift}</div>`;
    }).join('');
    const depends = (module.depends_on || []).map((edge) =>
      `<div class="tiny muted">依赖 ${esc(edge.target)}：${esc(edge.rationale || '')}</div>`).join('');
    return `
      <div class="sem-item">
        <div class="sem-head">
          <span class="mono">${esc(module.module_id)}</span>
          ${provenanceBadge(module.provenance)}
          <strong>${esc(module.name || '')}</strong>
          ${tags}
          <span class="tiny muted">所有者：${esc(module.owner || '未记录')} · 创建者：${esc(module.created_by || '')} · ${esc(formatTime(module.updated_at))}</span>
        </div>
        <div class="sem-body">${esc(module.function || '')}</div>
        ${annotations}
        ${evidence || '<div class="tiny warn">该模块没有绑定任何实现（无法核对到代码）</div>'}
        ${depends}
        <div class="tiny muted">目标：${(module.goal_ids || []).map(esc).join('、') || '未挂目标'}</div>
      </div>`;
  }).join('');

  const unbound = (data.unbound_implementations || []).length
    ? `<div class="sem-item">
         <div class="sem-head"><strong>未绑定到任何模块的实现</strong><span class="badge warn">${data.unbound_implementations.length}</span></div>
         ${data.unbound_implementations.map((item) => `<div class="mono tiny">${esc(item.path || item.implementation_id)}（${esc(item.provenance || '')}）</div>`).join('')}
       </div>`
    : '';

  tree.innerHTML = `
    <div class="sem-list">
      ${problemHtml || '<div class="tiny muted">未记录 Problem（问题层为空）</div>'}
      <div class="tiny muted" style="margin:8px 0 4px;">目标</div>
      ${goalHtml || '<div class="tiny muted">还没有 Goal</div>'}
      <div class="tiny muted" style="margin:8px 0 4px;">模块与证据</div>
      ${moduleHtml || '<div class="tiny muted">还没有 Module</div>'}
      ${unbound}
    </div>`;
}

function renderDrift() {
  const area = $('#driftArea');
  const badge = $('#driftBadge');
  const pending = state.drift.filter((item) => item.state === 'review_required');
  badge.textContent = `需要审查 ${pending.length} 项`;
  badge.className = pending.length ? 'badge warn' : 'badge ok';
  if (!state.drift.length) {
    area.innerHTML = emptyHtml('暂无语义漂移', '当前没有需要人工审查的漂移记录。');
    return;
  }
  area.innerHTML = `<div class="sem-list">${state.drift.map((item) => `<div class="sem-item">
    <div class="sem-head">
      <span class="mono">${esc(item.drift_id !== undefined ? `漂移 ${item.drift_id}` : '漂移记录')}</span>
      ${item.state === 'review_required' ? '<span class="badge warn">需要审查</span>' : statusBadge(item.state)}
      <span class="mono tiny">实现：${esc(item.implementation_id || '')}</span>
      <span class="tiny muted">${esc(formatTime(item.created_at))}</span>
    </div>
    <div class="sem-body">声明含义：${esc(item.declared_meaning || '')}</div>
    <div class="sem-body">实际含义：${esc(item.observed_meaning || '')}</div>
    <div class="tiny muted">证据：${esc(item.evidence || '')}</div>
  </div>`).join('')}</div>`;
}

/* ---------- 模块边界建议 ---------- */
async function loadModuleProposals() {
  if (!state.activeProjectId) {
    showGlobalError('请先在「项目」页选择当前项目。');
    return;
  }
  const area = $('#moduleProposalsArea');
  area.innerHTML = loadingHtml('正在分析代码关系并生成模块建议');
  try {
    const data = await withBusy('正在生成模块建议', () => api(projectPath(
      state.activeProjectId,
      '/module-proposals?max_files=6&target_lines=1500&max_lines=2200&max_tokens=30000&resolution=1.0'
    )));
    renderModuleProposals(data || {});
  } catch (error) {
    area.innerHTML = noticeHtml('error', error.message || '生成模块建议失败。');
  }
}

function renderModuleProposals(data) {
  const area = $('#moduleProposalsArea');
  const badge = $('#moduleProposalBadge');
  const summary = data.summary || {};
  const modules = data.modules || [];
  badge.textContent = `${modules.length} 个建议模块`;
  badge.className = 'badge info';
  if (!modules.length) {
    area.innerHTML = emptyHtml('暂无可分析模块', '请先扫描项目并建立代码索引，或调整包含路径。');
    return;
  }
  const summaryHtml = `<div class="table-wrap"><table>
    <tbody>
      <tr><th>文件节点</th><td>${esc(String(summary.node_count ?? '—'))}</td><th>关系边</th><td>${esc(String(summary.edge_count ?? '—'))}</td></tr>
      <tr><th>建议模块</th><td>${esc(String(summary.module_count ?? '—'))}</td><th>总行数</th><td>${esc(String(summary.total_lines ?? '—'))}</td></tr>
      <tr><th>模块度</th><td>${esc(String(summary.modularity ?? '—'))}</td><th>平均内聚 / 耦合</th><td>${esc(String(summary.average_cohesion ?? '—'))} / ${esc(String(summary.average_coupling ?? '—'))}</td></tr>
    </tbody>
  </table></div>`;
  const warnings = (data.warnings || []).map((item) => `<div class="notice warn">${esc(item)}</div>`).join('');
  const cards = modules.map((module) => {
    const rationale = (module.rationale || []).map((item) => `<li>${esc(item)}</li>`).join('');
    const files = (module.files || []).map((file) => `<li><span class="mono">${esc(file.path)}</span> <span class="tiny muted">${esc(String(file.lines))} 行</span></li>`).join('');
    const neighbors = (module.neighbor_modules || []).length
      ? `<div class="tiny muted" style="margin-top:6px;">相邻模块：${module.neighbor_modules.map((item) => esc(item.module_key)).join('、')}</div>`
      : '';
    return `<div class="card tight" style="margin-top:10px;">
      <h3><span class="mono">${esc(module.module_key)}</span> ${esc(module.suggested_name)} ${module.over_limit ? '<span class="badge danger">超出硬限制</span>' : '<span class="badge ok">规模通过</span>'}</h3>
      <div class="small">${esc(module.responsibility || '')}</div>
      <div class="tiny muted" style="margin-top:4px;">${esc(String(module.file_count))} 个文件 · ${esc(String(module.line_count))} 行 · 约 ${esc(String(module.estimated_tokens))} Token · 内聚 ${esc(String(module.cohesion))} · 耦合 ${esc(String(module.coupling))}</div>
      <ul class="small" style="margin:8px 0 8px 18px;">${rationale}</ul>
      <details><summary class="small">查看文件</summary><ul class="small" style="margin:8px 0 8px 18px;">${files}</ul></details>
      ${neighbors}
    </div>`;
  }).join('');
  area.innerHTML = `${summaryHtml}${warnings}<div class="notice info">这是只读建议，不会自动写入语义层。请人工确认目标与边界后，再使用 declare_modules 命令落库。</div>${cards}`;
}

/* ---------- 语义：标签与注释 ---------- */
async function loadTags(objectType, objectId) {
  if (!requireActiveProject()) return;
  if (!objectId) { showGlobalError('请填写标签对象 ID。'); return; }
  $('#tagListArea').innerHTML = loadingHtml('正在加载标签');
  const params = new URLSearchParams({ object_type: objectType, object_id: objectId });
  const data = await api(projectPath(state.activeProjectId, `/semantic/tags?${params.toString()}`));
  state.tags = (data && data.tags) || [];
  renderTags();
}

function renderTags() {
  const area = $('#tagListArea');
  if (!state.tags.length) { area.innerHTML = emptyHtml('暂无标签', '该对象还没有标签。'); return; }
  area.innerHTML = renderTagCards(state.tags, true);
}

async function createTag(form) {
  if (!requireActiveProject()) return;
  const values = formValues(form);
  if (!values.object_id || !values.tag || !values.rationale) {
    showGlobalError('对象 ID、标签与依据均为必填项。'); return;
  }
  await withBusy('正在新增标签', () => api(projectPath(state.activeProjectId, '/semantic/tags'), {
    method: 'POST',
    body: {
      object_type: values.object_type, object_id: values.object_id, tag: values.tag,
      rationale: values.rationale, provenance: values.provenance || 'AI', actor: values.actor || 'AI',
    },
  }));
  toast('标签已新增。');
  form.reset();
  await loadTags(values.object_type, values.object_id);
  await refreshSemanticDetailIfOpen(values.object_type, values.object_id);
}

function openTagEditor(tagId) {
  const tag = state.tags.find((item) => String(item.tag_id) === String(tagId))
    || state.detailTags.find((item) => String(item.tag_id) === String(tagId));
  if (!tag) { toast('未找到要编辑的标签。', 'error'); return; }
  $('#editModalTitle').textContent = `编辑标签 ${tag.tag_id}`;
  $('#editModalBody').innerHTML = `
    <form id="tagEditForm" class="form-grid" autocomplete="off">
      <div class="field full"><label for="editTagValue">标签<span class="req">*</span></label>
        <input id="editTagValue" type="text" required value="${esc(tag.tag || '')}" /></div>
      <div class="field full"><label for="editTagRationale">依据<span class="req">*</span></label>
        <input id="editTagRationale" type="text" required value="${esc(tag.rationale || '')}" /></div>
      <div class="field"><label for="editTagProvenance">来源</label>
        <select id="editTagProvenance">${['Human', 'AI', 'System'].map((p) => `<option value="${p}"${tag.provenance === p ? ' selected' : ''}>${esc(provenanceLabel(p))}</option>`).join('')}</select></div>
      <div class="field"><label for="editTagActor">操作者</label>
        <input id="editTagActor" type="text" value="${esc(tag.actor || 'AI')}" /></div>
      <div class="full btn-row"><button type="submit" class="btn primary">保存标签</button></div>
    </form>`;
  $('#tagEditForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    const body = {
      tag: form.editTagValue.value.trim(),
      rationale: form.editTagRationale.value.trim(),
      provenance: form.editTagProvenance.value,
      actor: form.editTagActor.value.trim() || 'AI',
    };
    if (!body.tag || !body.rationale) { showGlobalError('标签与依据不能为空。'); return; }
    try {
      await withBusy('正在保存标签', () => api(projectPath(state.activeProjectId, `/semantic/tags/${encodeURIComponent(tag.tag_id)}`), { method: 'PUT', body }));
      toast('标签已更新。');
      closeModal('editModal');
      await loadTags(tag.object_type, tag.object_id);
      await refreshSemanticDetailIfOpen(tag.object_type, tag.object_id);
    } catch (error) { handleError(error); }
  });
  openModal('editModal');
}

async function loadAnnotations(objectType, objectId) {
  if (!requireActiveProject()) return;
  if (!objectId) { showGlobalError('请填写注释对象 ID。'); return; }
  $('#annotationListArea').innerHTML = loadingHtml('正在加载注释');
  const params = new URLSearchParams({ object_type: objectType, object_id: objectId });
  const data = await api(projectPath(state.activeProjectId, `/semantic/annotations?${params.toString()}`));
  state.annotations = (data && data.annotations) || [];
  renderAnnotations();
}

function renderAnnotations() {
  const area = $('#annotationListArea');
  if (!state.annotations.length) { area.innerHTML = emptyHtml('暂无注释', '该对象还没有注释。'); return; }
  area.innerHTML = renderAnnotationCards(state.annotations, true);
}

async function createAnnotation(form) {
  if (!requireActiveProject()) return;
  const values = formValues(form);
  if (!values.object_id || !values.meaning || !values.rationale) {
    showGlobalError('对象 ID、含义与依据均为必填项。'); return;
  }
  if (!values.trigger || !values.gap || !values.response) {
    showGlobalError('触发条件、缺口与响应均为必填项。'); return;
  }
  if (values.object_type === 'module' && (!values.engineering_problem || !values.engineering_goal || !values.mathematical_problem)) {
    showGlobalError('模块注释必须填写工程问题、工程目标与数学问题。'); return;
  }
  const body = {
    object_type: values.object_type, object_id: values.object_id,
    meaning: values.meaning, rationale: values.rationale,
    engineering_problem: values.engineering_problem || '',
    engineering_goal: values.engineering_goal || '',
    mathematical_problem: values.mathematical_problem || '',
    trigger: values.trigger || '', gap: values.gap || '', response: values.response || '',
    reason_trigger: values.trigger || '', reason_gap: values.gap || '', reason_response: values.response || '',
    provenance: values.provenance || 'AI', actor: values.actor || 'AI',
  };
  await withBusy('正在新增注释', () => api(projectPath(state.activeProjectId, '/semantic/annotations'), { method: 'POST', body }));
  toast('注释已新增。');
  form.reset();
  await loadAnnotations(values.object_type, values.object_id);
  await refreshSemanticDetailIfOpen(values.object_type, values.object_id);
}

function openAnnotationEditor(annotationId) {
  const item = state.annotations.find((row) => String(row.annotation_id) === String(annotationId))
    || state.detailAnnotations.find((row) => String(row.annotation_id) === String(annotationId));
  if (!item) { toast('未找到要编辑的注释。', 'error'); return; }
  $('#editModalTitle').textContent = `编辑注释 ${item.annotation_id}`;
  $('#editModalBody').innerHTML = `
    <form id="annotationEditForm" class="form-grid" autocomplete="off">
      <div class="field full"><label for="editAnnotationMeaning">含义<span class="req">*</span></label>
        <textarea id="editAnnotationMeaning" required>${esc(item.meaning || '')}</textarea></div>
      <div class="field full"><label for="editAnnotationRationale">依据<span class="req">*</span></label>
        <input id="editAnnotationRationale" type="text" required value="${esc(item.rationale || '')}" /></div>
      <div class="field"><label for="editAnnotationTrigger">触发条件</label>
        <input id="editAnnotationTrigger" type="text" value="${esc(item.reason_trigger || '')}" /></div>
      <div class="field"><label for="editAnnotationGap">缺口</label>
        <input id="editAnnotationGap" type="text" value="${esc(item.reason_gap || '')}" /></div>
      <div class="field full"><label for="editAnnotationResponse">响应</label>
        <input id="editAnnotationResponse" type="text" value="${esc(item.reason_response || '')}" /></div>
      <div class="field"><label for="editAnnotationProvenance">来源</label>
        <select id="editAnnotationProvenance">${['Human', 'AI', 'System'].map((p) => `<option value="${p}"${item.provenance === p ? ' selected' : ''}>${esc(provenanceLabel(p))}</option>`).join('')}</select></div>
      <div class="field"><label for="editAnnotationActor">操作者</label>
        <input id="editAnnotationActor" type="text" value="${esc(item.actor || 'AI')}" /></div>
      <div class="full btn-row"><button type="submit" class="btn primary">保存注释</button></div>
    </form>`;
  $('#annotationEditForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    const body = {
      meaning: form.editAnnotationMeaning.value.trim(),
      rationale: form.editAnnotationRationale.value.trim(),
      trigger: form.editAnnotationTrigger.value.trim(),
      gap: form.editAnnotationGap.value.trim(),
      response: form.editAnnotationResponse.value.trim(),
      reason_trigger: form.editAnnotationTrigger.value.trim(),
      reason_gap: form.editAnnotationGap.value.trim(),
      reason_response: form.editAnnotationResponse.value.trim(),
      provenance: form.editAnnotationProvenance.value,
      actor: form.editAnnotationActor.value.trim() || 'AI',
    };
    if (!body.meaning || !body.rationale) { showGlobalError('含义与依据不能为空。'); return; }
    try {
      await withBusy('正在保存注释', () => api(projectPath(state.activeProjectId, `/semantic/annotations/${encodeURIComponent(item.annotation_id)}`), { method: 'PUT', body }));
      toast('注释已更新。');
      closeModal('editModal');
      await loadAnnotations(item.object_type, item.object_id);
      await refreshSemanticDetailIfOpen(item.object_type, item.object_id);
    } catch (error) { handleError(error); }
  });
  openModal('editModal');
}

function refreshSemanticDetailIfOpen(type, id) {
  const open = $('#semanticModal').classList.contains('open');
  if (open && state.currentSemanticDetail && state.currentSemanticDetail.type === type && state.currentSemanticDetail.id === id) {
    return openSemanticDetail(type, id, true);
  }
  return Promise.resolve();
}

/* ---------- 语义：详情 ---------- */
async function openSemanticDetail(type, id, refresh) {
  if (!requireActiveProject()) return;
  state.currentSemanticDetail = { type, id };
  openModal('semanticModal');
  $('#semanticModalTitle').textContent = `${objectTypeLabel(type)}详情：${id}`;
  $('#semanticModalBody').innerHTML = loadingHtml('正在读取语义详情');
  try {
    if (type === 'module') {
      const data = await api(projectPath(state.activeProjectId, `/semantic/modules/${encodeURIComponent(id)}/meaning`));
      state.currentModuleMeaning = unwrapMeaning(data);
      renderModuleDetail(state.currentModuleMeaning, id);
    } else if (type === 'goal') {
      const data = await api(projectPath(state.activeProjectId, `/semantic/goals/${encodeURIComponent(id)}/modules`));
      renderGoalDetail(data, id);
    } else if (type === 'problem') {
      const data = await api(projectPath(state.activeProjectId, `/semantic/problems/${encodeURIComponent(id)}/chain`));
      renderProblemDetail(data, id);
    } else if (type === 'implementation') {
      $('#semanticModalBody').innerHTML = emptyHtml('实现详情', '实现对象请在文件或符号的「语义信息」中查看，或通过模块语义详情访问。');
    } else {
      $('#semanticModalBody').innerHTML = emptyHtml('暂不支持的对象类型', '当前仅支持问题、目标、模块与实现的语义详情。');
    }
  } catch (error) {
    handleError(error);
    $('#semanticModalBody').innerHTML = noticeHtml('error', error.message || '读取语义详情失败。');
  }
}

function unwrapMeaning(data) {
  if (!data) return {};
  if (data.module) return data;
  if (data.meaning) return data.meaning;
  return data;
}

function renderModuleDetail(meaning, moduleId) {
  const data = meaning || {};
  const module = data.module || {};
  const primary = data.primary_goal || {};
  const goals = data.goals || [];
  const tags = data.tags || [];
  const annotations = data.annotations || [];
  const relations = data.relations || [];
  const history = data.history || [];
  const implementations = data.implementations || [];
  const problemChain = data.problem_chain || {};
  const problems = Array.isArray(problemChain) ? problemChain : (problemChain.problems || []);
  state.detailTags = tags;
  state.detailAnnotations = annotations;

  const body = `
    ${data.review_required ? noticeHtml('warn', '需要审查：该模块的语义存在漂移，需人工确认，系统不会自动裁决。') : ''}
    <div class="detail-section">
      <h3>模块</h3>
      ${kvHtml([
        ['模块 ID', `<span class="mono">${esc(module.module_id || moduleId)}</span>`],
        ['名称', esc(module.name || '')],
        ['职责', esc(module.function || module.description || '')],
        ['状态', statusBadge(module.state)],
        ['来源', esc(provenanceLabel(module.provenance))],
        ['创建者', esc(module.created_by || '')],
        ['创建时间', formatTime(module.created_at)],
        ['更新时间', formatTime(module.updated_at)],
      ])}
    </div>
    <div class="detail-section">
      <h3>主要目标</h3>
      ${primary && Object.keys(primary).length ? `<div class="sem-item"><div class="sem-head"><span class="mono">${esc(primary.goal_id || '')}</span><span class="sem-title">${esc(primary.title || '')}</span>${statusBadge(primary.state)}</div><div class="sem-body">${esc(primary.description || '')}</div></div>` : emptyHtml('暂无主要目标', '该模块没有关联的主要目标。')}
    </div>
    <div class="detail-section">
      <h3>目标 <span class="badge">${goals.length}</span></h3>
      ${goals.length ? `<div class="sem-list">${goals.map(renderSemanticObjectCard('goal')).join('')}</div>` : emptyHtml('暂无目标', '该模块没有关联目标。')}
    </div>
    <div class="detail-section">
      <h3>问题 <span class="badge">${problems.length}</span></h3>
      ${problems.length ? `<div class="sem-list">${problems.map(renderSemanticObjectCard('problem')).join('')}</div>` : emptyHtml('暂无问题', '该模块没有关联问题。')}
    </div>
    <div class="detail-section">
      <h3>标签 <span class="badge">${tags.length}</span></h3>
      ${renderTagCards(tags, true)}
      <details class="write-panel"><summary>展开写操作：新增标签</summary>
<form id="moduleTagForm" class="form-grid" style="margin-top:10px;" autocomplete="off">
        <div class="field"><label for="moduleTagValue">新增标签<span class="req">*</span></label><input id="moduleTagValue" type="text" required placeholder="例如：索引" /></div>
        <div class="field"><label for="moduleTagRationale">依据<span class="req">*</span></label><input id="moduleTagRationale" type="text" required placeholder="添加理由" /></div>
        <div class="field"><label for="moduleTagProvenance">来源</label><select id="moduleTagProvenance"><option value="AI">AI</option><option value="Human">人工</option><option value="System">系统</option></select></div>
        <div class="field" style="justify-content:flex-end;"><button type="submit" class="btn primary">新增标签</button></div>
      </form>
</details>
    </div>
    <div class="detail-section">
      <h3>注释 <span class="badge">${annotations.length}</span></h3>
      ${renderAnnotationCards(annotations, true)}
      <details class="write-panel"><summary>展开写操作：新增注释</summary>
<form id="moduleAnnotationForm" class="form-grid" style="margin-top:10px;" autocomplete="off">
        <div class="field full"><label for="moduleAnnotationMeaning">含义<span class="req">*</span></label><textarea id="moduleAnnotationMeaning" required placeholder="该模块的语义含义"></textarea></div>
        <div class="field full"><label for="moduleAnnotationRationale">依据<span class="req">*</span></label><input id="moduleAnnotationRationale" type="text" required placeholder="依据" /></div>
        <div class="field full"><label for="moduleAnnotationEngineeringProblem">工程问题<span class="req">*</span></label><input id="moduleAnnotationEngineeringProblem" type="text" required placeholder="工程层面要解决的问题" /></div>
        <div class="field full"><label for="moduleAnnotationEngineeringGoal">工程目标<span class="req">*</span></label><input id="moduleAnnotationEngineeringGoal" type="text" required placeholder="工程层面要达成的目标" /></div>
        <div class="field full"><label for="moduleAnnotationMathProblem">数学问题<span class="req">*</span></label><input id="moduleAnnotationMathProblem" type="text" required placeholder="数学层面的问题表述" /></div>
        <div class="field"><label for="moduleAnnotationTrigger">触发条件<span class="req">*</span></label><input id="moduleAnnotationTrigger" type="text" required /></div>
        <div class="field"><label for="moduleAnnotationGap">缺口<span class="req">*</span></label><input id="moduleAnnotationGap" type="text" required /></div>
        <div class="field full"><label for="moduleAnnotationResponse">响应<span class="req">*</span></label><input id="moduleAnnotationResponse" type="text" required /></div>
        <div class="field"><label for="moduleAnnotationProvenance">来源</label><select id="moduleAnnotationProvenance"><option value="AI">AI</option><option value="Human">人工</option><option value="System">系统</option></select></div>
        <div class="full btn-row"><button type="submit" class="btn primary">新增注释</button></div>
      </form>
</details>
    </div>
    <div class="detail-section">
      <h3>语义关系 <span class="badge">${relations.length}</span></h3>
      ${renderSemanticRelations(relations, moduleId)}
      <details class="write-panel"><summary>展开写操作：建立语义关系</summary>
<form id="moduleRelationForm" class="form-grid" style="margin-top:10px;" autocomplete="off">
        <div class="field full"><label for="moduleRelationShape">关系类型<span class="req">*</span></label>
          <select id="moduleRelationShape">
            <option value="module|implements|goal">模块实现目标</option>
            <option value="module|realized_by|implementation">模块由实现支撑</option>
          </select></div>
        <div class="field"><label for="moduleRelationSource">源对象类型</label><input id="moduleRelationSource" type="text" value="${esc(moduleId)}" readonly /></div>
        <div class="field"><label for="moduleRelationTarget">目标对象 ID<span class="req">*</span></label><input id="moduleRelationTarget" type="text" required list="semanticObjectIdList" placeholder="例如：G-000001 或 I-000001" /></div>
        <div class="field full"><label for="moduleRelationRationale">依据<span class="req">*</span></label><input id="moduleRelationRationale" type="text" required placeholder="建立该关系的理由" /></div>
        <div class="field"><label for="moduleRelationTrigger">触发条件<span class="req">*</span></label><input id="moduleRelationTrigger" type="text" required /></div>
        <div class="field"><label for="moduleRelationGap">缺口<span class="req">*</span></label><input id="moduleRelationGap" type="text" required /></div>
        <div class="field full"><label for="moduleRelationResponse">响应<span class="req">*</span></label><input id="moduleRelationResponse" type="text" required /></div>
        <div class="field"><label for="moduleRelationProvenance">来源</label><select id="moduleRelationProvenance"><option value="AI">AI</option><option value="Human">人工</option><option value="System">系统</option></select></div>
        <div class="field"><label for="moduleRelationActor">操作者</label><input id="moduleRelationActor" type="text" value="AI" /></div>
        <div class="full btn-row"><button type="submit" class="btn primary">建立语义关系</button></div>
      </form>
</details>
    </div>
    <div class="detail-section">
      <h3>语义历史 <span class="badge">${history.length}</span></h3>
      ${renderHistoryCards(history)}
    </div>
    <div class="detail-section">
      <h3>实现 <span class="badge">${implementations.length}</span></h3>
      ${implementations.length ? `<div class="sem-list">${implementations.map((impl) => `<div class="sem-item"><div class="sem-head"><span class="pill">实现</span><span class="mono">${esc(impl.implementation_id || '')}</span>${statusBadge(impl.state)}</div><div class="sem-body">引用：${esc(kindLabel(impl.reference_type))} ${esc(impl.reference_id || '')}</div><div class="sem-body">实际含义：${esc(impl.observed_meaning || '')}</div></div>`).join('')}</div>` : emptyHtml('暂无实现', '该模块没有关联实现。')}
    </div>`;
  $('#semanticModalBody').innerHTML = body;
  attachModuleDetailForms(moduleId);
}

function renderSemanticObjectCard(type) {
  return (item) => {
    const raw = item && item.data ? item : { data: item, object_id: item.object_id || item.id || '' };
    const data = raw.data || item || {};
    const id = raw.object_id || data[`${type}_id`] || '';
    return `<div class="sem-item">
      <div class="sem-head">
        <span class="mono">${esc(id)}</span>
        <span class="sem-title">${esc(semTitle(type, data))}</span>
        ${statusBadge(data.state)}
        <button type="button" class="btn small ghost" data-action="open-semantic" data-type="${esc(type)}" data-id="${esc(id)}">查看详情</button>
      </div>
      <div class="sem-body">${esc(data.description || data.definition || data.observed_meaning || '')}</div>
    </div>`;
  };
}

function attachModuleDetailForms(moduleId) {
  const tagForm = $('#moduleTagForm');
  if (tagForm) {
    tagForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const value = $('#moduleTagValue').value.trim();
      const rationale = $('#moduleTagRationale').value.trim();
      if (!value || !rationale) { showGlobalError('标签与依据均不能为空。'); return; }
      try {
        await withBusy('正在新增标签', () => api(projectPath(state.activeProjectId, '/semantic/tags'), {
          method: 'POST',
          body: { object_type: 'module', object_id: moduleId, tag: value, rationale, provenance: $('#moduleTagProvenance').value, actor: 'AI' },
        }));
        toast('标签已新增。');
        await openSemanticDetail('module', moduleId, true);
      } catch (error) { handleError(error); }
    });
  }
  const annotationForm = $('#moduleAnnotationForm');
  if (annotationForm) {
    annotationForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const values = {
        meaning: $('#moduleAnnotationMeaning').value.trim(),
        rationale: $('#moduleAnnotationRationale').value.trim(),
        engineering_problem: $('#moduleAnnotationEngineeringProblem').value.trim(),
        engineering_goal: $('#moduleAnnotationEngineeringGoal').value.trim(),
        mathematical_problem: $('#moduleAnnotationMathProblem').value.trim(),
        trigger: $('#moduleAnnotationTrigger').value.trim(),
        gap: $('#moduleAnnotationGap').value.trim(),
        response: $('#moduleAnnotationResponse').value.trim(),
        provenance: $('#moduleAnnotationProvenance').value,
      };
      if (!values.meaning || !values.rationale || !values.trigger || !values.gap || !values.response
          || !values.engineering_problem || !values.engineering_goal || !values.mathematical_problem) {
        showGlobalError('含义、依据、触发条件、缺口、响应、工程问题、工程目标与数学问题均为必填项。'); return;
      }
      try {
        await withBusy('正在新增注释', () => api(projectPath(state.activeProjectId, '/semantic/annotations'), {
          method: 'POST',
          body: {
            object_type: 'module', object_id: moduleId,
            meaning: values.meaning, rationale: values.rationale,
            engineering_problem: values.engineering_problem, engineering_goal: values.engineering_goal,
            mathematical_problem: values.mathematical_problem,
            trigger: values.trigger, gap: values.gap, response: values.response,
            reason_trigger: values.trigger, reason_gap: values.gap, reason_response: values.response,
            provenance: values.provenance, actor: 'AI',
          },
        }));
        toast('注释已新增。');
        await openSemanticDetail('module', moduleId, true);
      } catch (error) { handleError(error); }
    });
  }
  const relationForm = $('#moduleRelationForm');
  if (relationForm) {
    relationForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const shape = $('#moduleRelationShape').value.split('|');
      const targetId = $('#moduleRelationTarget').value.trim();
      const rationale = $('#moduleRelationRationale').value.trim();
      const trigger = $('#moduleRelationTrigger').value.trim();
      const gap = $('#moduleRelationGap').value.trim();
      const response = $('#moduleRelationResponse').value.trim();
      if (!targetId || !rationale || !trigger || !gap || !response) {
        showGlobalError('目标对象 ID、依据、触发条件、缺口与响应均为必填项。'); return;
      }
      const existing = ((state.currentModuleMeaning && state.currentModuleMeaning.relations) || []).some((relation) =>
        relation.source_type === shape[0] && relation.source_id === moduleId
        && relation.relation_type === shape[1] && relation.target_type === shape[2]
        && relation.target_id === targetId && relation.state !== 'deprecated');
      if (existing) {
        showGlobalError('该语义关系已存在，无需重复建立。');
        return;
      }
      const body = {
        source_type: shape[0], source_id: moduleId, relation_type: shape[1], target_type: shape[2], target_id: targetId,
        rationale, trigger, gap, response,
        reason_trigger: trigger, reason_gap: gap, reason_response: response,
        provenance: $('#moduleRelationProvenance').value, actor: $('#moduleRelationActor').value.trim() || 'AI',
        state: 'active',
      };
      try {
        await withBusy('正在建立语义关系', () => api(projectPath(state.activeProjectId, '/semantic/relations'), { method: 'POST', body }));
        toast('语义关系已建立。');
        await openSemanticDetail('module', moduleId, true);
      } catch (error) { handleError(error); }
    });
  }
}

function renderGoalDetail(data, goalId) {
  const goal = data.goal || {};
  const modules = data.modules || [];
  const implementations = data.implementations || [];
  const tags = data.tags || [];
  const annotations = data.annotations || [];
  const history = data.history || [];
  $('#semanticModalBody').innerHTML = `
    <div class="detail-section"><h3>目标</h3>${kvHtml([
      ['目标 ID', `<span class="mono">${esc(goal.goal_id || goalId)}</span>`],
      ['标题', esc(goal.title || '')],
      ['描述', esc(goal.description || '')],
      ['状态', statusBadge(goal.state)],
      ['来源', esc(provenanceLabel(goal.provenance))],
    ])}</div>
    <div class="detail-section"><h3>实现模块 <span class="badge">${modules.length}</span></h3>
      ${modules.length ? `<div class="sem-list">${modules.map(renderSemanticObjectCard('module')).join('')}</div>` : emptyHtml('暂无实现模块', '尚未有模块实现该目标。')}
    </div>
    <div class="detail-section"><h3>实现 <span class="badge">${implementations.length}</span></h3>
      ${implementations.length ? `<div class="sem-list">${implementations.map((impl) => `<div class="sem-item"><div class="sem-head"><span class="mono">${esc(impl.implementation_id || '')}</span>${statusBadge(impl.state)}</div><div class="sem-body">${esc(impl.observed_meaning || '')}</div></div>`).join('')}</div>` : emptyHtml('暂无实现', '该目标没有关联实现。')}
    </div>
    <div class="detail-section"><h3>标签 <span class="badge">${tags.length}</span></h3>${renderTagCards(tags, false)}</div>
    <div class="detail-section"><h3>注释 <span class="badge">${annotations.length}</span></h3>${renderAnnotationCards(annotations, false)}</div>
    <div class="detail-section"><h3>语义历史 <span class="badge">${history.length}</span></h3>${renderHistoryCards(history)}</div>`;
}

function renderProblemDetail(data, problemId) {
  const problem = data.problem || {};
  const goals = data.goals || [];
  const modules = data.modules || [];
  const implementations = data.implementations || [];
  $('#semanticModalBody').innerHTML = `
    <div class="detail-section"><h3>问题</h3>${kvHtml([
      ['问题 ID', `<span class="mono">${esc(problem.problem_id || problemId)}</span>`],
      ['标题', esc(problem.title || '')],
      ['定义', esc(problem.definition || '')],
      ['形式化定义', esc(problem.formalization || '')],
      ['约束', esc(problem.constraints || '')],
      ['状态', statusBadge(problem.state)],
      ['来源', esc(provenanceLabel(problem.provenance))],
    ])}</div>
    <div class="detail-section"><h3>目标链路 <span class="badge">${goals.length}</span></h3>
      ${goals.length ? `<div class="sem-list">${goals.map(renderSemanticObjectCard('goal')).join('')}</div>` : emptyHtml('暂无目标', '该问题尚未推导出目标。')}
    </div>
    <div class="detail-section"><h3>关联模块 <span class="badge">${modules.length}</span></h3>
      ${modules.length ? `<div class="sem-list">${modules.map(renderSemanticObjectCard('module')).join('')}</div>` : emptyHtml('暂无模块', '该问题尚未关联模块。')}
    </div>
    <div class="detail-section"><h3>实现 <span class="badge">${implementations.length}</span></h3>
      ${implementations.length ? `<div class="sem-list">${implementations.map((impl) => `<div class="sem-item"><div class="sem-head"><span class="mono">${esc(impl.implementation_id || '')}</span>${statusBadge(impl.state)}</div><div class="sem-body">${esc(impl.observed_meaning || '')}</div></div>`).join('')}</div>` : emptyHtml('暂无实现', '该问题没有关联实现。')}
    </div>`;
}

/* ---------- 上下文构建 ---------- */
function populateContextProjects() {
  const select = $('#contextProject');
  if (!select) return;
  select.innerHTML = '<option value="">请选择项目</option>' + state.projects.map((p) =>
    `<option value="${esc(p.project_id)}">${esc(p.name)}（${esc(p.project_id)}）</option>`
  ).join('');
  select.value = state.activeProjectId || '';
}

async function buildContext(form) {
  const values = formValues(form);
  if (!values.project_id) { showGlobalError('请选择用于构建上下文的项目。'); return; }
  if (!values.task) { showGlobalError('任务描述不能为空。'); return; }
  const maxItems = Math.max(1, Math.min(100, Number(values.max_items) || 8));
  setActiveProject(values.project_id, { silent: true });
  $('#contextResultArea').innerHTML = loadingHtml('正在通过上下文网关构建上下文');
  const data = await api(projectPath(values.project_id, '/context'), {
    method: 'POST', body: { task: values.task, max_items: maxItems },
  });
  state.contextPackage = data;
  state.contextRawText = JSON.stringify(data, null, 2);
  renderContextResult(values.task);
}

function renderContextResult(task) {
  const area = $('#contextResultArea');
  const pack = state.contextPackage;
  if (!pack) { area.innerHTML = emptyHtml('尚未构建上下文', '填写任务描述后点击「构建上下文」。'); return; }
  const items = pack.items || [];
  const tokens = pack.total_tokens !== undefined ? pack.total_tokens : '';
  const fileCount = items.length;
  const itemCards = items.map((item, index) => {
    const semantic = item.semantic || item.semantic_info || null;
    let semanticHtml = '';
    if (semantic) {
      if (Array.isArray(semantic)) semanticHtml = semantic.map((s) => `<span class="pill">${esc(typeof s === 'string' ? s : (s.tag || s.meaning || JSON.stringify(s)))}</span>`).join(' ');
      else if (typeof semantic === 'string') semanticHtml = `<span class="pill">${esc(semantic)}</span>`;
      else {
        const tags = semantic.tags || [];
        const meaning = semantic.meaning || semantic.observed_meaning || semantic.title || '';
        semanticHtml = [
          tags.length ? tags.map((t) => `<span class="pill">${esc(t.tag || t)}</span>`).join(' ') : '',
          meaning ? `<span class="tiny muted">语义含义：${esc(meaning)}</span>` : '',
        ].filter(Boolean).join(' ');
      }
    }
    const content = item.content ? `<details class="raw"><summary>内容预览${item.tokens !== undefined ? `（Token ${esc(item.tokens)}）` : ''}</summary><div class="raw-body"><pre class="code">${esc(item.content)}</pre></div></details>` : '';
    return `<div class="sem-item">
      <div class="sem-head">
        <span class="badge">#${index + 1}</span>
        <span class="mono break">${esc(item.path || item.id || '')}</span>
        <span class="pill">${esc(kindLabel(item.kind))}</span>
        <span class="pill tokens">得分 ${formatScore(item.score)}</span>
      </div>
      <div class="sem-body" title="${esc(item.reason || '')}">选取原因：${esc(reasonLabel(item.reason))}</div>
      ${semanticHtml ? `<div class="sem-body" style="margin-top:4px;">语义标签/含义：${semanticHtml}</div>` : ''}
      ${content}
    </div>`;
  }).join('');

  area.innerHTML = `
    <div class="card">
      <h3>构建结果</h3>
      <div class="grid cols-4" style="margin-bottom:12px;">
        <div class="metric"><div class="label">文件数量</div><div class="value">${esc(fileCount)}</div><div class="sub">已选入上下文的条目</div></div>
        <div class="metric"><div class="label">Token 估算</div><div class="value">${esc(tokens)}</div><div class="sub">上下文包总 Token</div></div>
        <div class="metric"><div class="label">项目 ID</div><div class="value mono" style="font-size:16px;">${esc(pack.project_id || state.activeProjectId || '')}</div></div>
        <div class="metric"><div class="label">任务</div><div class="value break" style="font-size:14px;">${esc(task || pack.task || '')}</div></div>
      </div>
      <h3>上下文条目 <span class="badge">${items.length}</span></h3>
      ${items.length ? `<div class="sem-list">${itemCards}</div>` : emptyHtml('没有选中任何文件', '可尝试调整任务描述或增加最大文件数。')}
    </div>
    <div class="card">
      <h3>原始上下文包</h3>
      <div class="btn-row" style="margin-bottom:8px;">
        <button type="button" class="btn" data-action="toggle-raw" data-target="rawContext">展开 / 收起 JSON</button>
        <button type="button" class="btn primary" data-action="copy-raw" data-target="rawContext">复制 JSON</button>
      </div>
      <pre class="json" id="rawContext" hidden>${esc(state.contextRawText)}</pre>
    </div>`;
}

function copyText(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    return navigator.clipboard.writeText(text);
  }
  return new Promise((resolve, reject) => {
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    try {
      const ok = document.execCommand('copy');
      document.body.removeChild(area);
      if (ok) resolve(); else reject(new Error('浏览器不支持自动复制，请手动选择内容复制。'));
    } catch (error) {
      document.body.removeChild(area);
      reject(new Error('浏览器不支持自动复制，请手动选择内容复制。'));
    }
  });
}

/* ---------- 系统 ---------- */
async function loadSystemOverview() {
  $('#overviewArea').innerHTML = loadingHtml('正在加载系统概览');
  const data = await api('/api/system/overview');
  const metrics = flattenMetrics(data || {});
  if (!metrics.length) {
    $('#overviewArea').innerHTML = emptyHtml('暂无概览数据', '系统尚未返回任何概览指标。');
    return;
  }
  const head = metrics.slice(0, 8);
  const rest = metrics.slice(8);
  const grid = (items) => `<div class="grid cols-4">${items.map(([k, v]) => metricCardByLabel(k, v)).join('')}</div>`;
  $('#overviewArea').innerHTML = grid(head)
    + (rest.length ? `<details class="more-metrics"><summary>再看 ${rest.length} 项指标（语义、审计、扫描）</summary>${grid(rest)}</details>` : '');
}

function metricCardByLabel(label, value) {
  let display;
  if (value === null || value === undefined) display = '';
  else if (typeof value === 'boolean') display = value ? '是' : '否';
  else display = String(value);
  return `<div class="metric"><div class="label">${esc(label)}</div><div class="value break${display.length > 24 ? ' long' : ''}" title="${esc(display)}">${esc(maskPath(display))}</div></div>`;
}

async function loadSystemHealth() {
  $('#healthArea').innerHTML = loadingHtml('正在执行健康检查');
  const data = await api('/api/system/health');
  const issues = (data && data.issues) || [];
  const counts = (data && data.counts) || {};
  const countsHtml = Object.keys(counts).length
    ? `<div class="grid cols-4" style="margin-bottom:12px;">${flattenMetrics(counts).map(([k, v]) => metricCardByLabel(k, v)).join('')}</div>`
    : '';
  let issuesHtml;
  if (!issues.length) {
    issuesHtml = noticeHtml('ok', '未发现健康问题，系统状态正常。');
  } else {
    const issueLabels = {
      missing_project_root: '项目根目录缺失',
      failed_index_runs: '存在失败的索引运行',
      orphan_symbols: '存在孤立符号',
    };
    issuesHtml = `<div class="sem-list">${issues.map((issue) => {
      if (typeof issue === 'string') return `<div class="sem-item"><div class="sem-body">${esc(issue)}</div></div>`;
      const title = issueLabels[issue.type] || issue.title || issue.issue_type || issue.message || '健康问题';
      const severity = issue.severity || issue.level || issue.status;
      return `<div class="sem-item">
        <div class="sem-head">
          <span class="sem-title">${esc(title)}</span>
          ${severity ? `<span class="badge warn">${esc(severityLabel(severity))}</span>` : ''}
          ${issue.project_id ? `<span class="mono tiny">${esc(issue.project_id)}</span>` : ''}
        </div>
        ${issue.detail && issue.detail !== title ? `<div class="sem-body">详情：${esc(issue.detail)}</div>` : ''}
        ${issue.suggestion ? `<div class="tiny muted">建议：${esc(issue.suggestion)}</div>` : ''}
      </div>`;
    }).join('')}</div>`;
  }
  $('#healthArea').innerHTML = countsHtml + issuesHtml;
}

function severityLabel(value) {
  const map = { error: '错误', warning: '警告', warn: '警告', info: '提示', critical: '严重', ok: '正常' };
  return map[value] || String(value);
}

async function loadSystemAudit(limit) {
  $('#auditArea').innerHTML = loadingHtml('正在加载审计日志');
  const data = await api(`/api/system/audit?limit=${encodeURIComponent(limit || 50)}`);
  const sections = [
    ['operations', '操作日志'], ['tokens', 'Token 审计'],
    ['decisions', '决策审计'], ['changes', '变更审计'],
  ];
  let html = '';
  sections.forEach(([key, label]) => {
    const rows = (data && data[key]) || [];
    html += `<div class="detail-section"><h3>${esc(label)} <span class="badge">${rows.length}</span></h3>`;
    if (!rows.length) {
      html += emptyHtml('暂无记录', `没有${label}记录。`);
    } else {
      const dateColumns = ['timestamp', 'created_at', 'updated_at', 'started_at', 'finished_at'];
      const columns = Object.keys(rows[0]).slice(0, 8).map((column) => {
        let render;
        if (column === 'result') render = (row) => statusBadge(row.result);
        else if (column === 'status' || column === 'state') render = (row) => statusBadge(row[column]);
        else if (dateColumns.includes(column)) render = (row) => esc(formatTime(row[column]));
        else render = (row) => textValue(row[column]);
        return {
          key: column,
          label: COLUMN_LABELS[column] || column,
          cls: dateColumns.includes(column) ? 'nowrap' : '',
          render,
        };
      });
      html += tableHtml(columns, rows);
    }
    html += '</div>';
  });
  $('#auditArea').innerHTML = html;
}

async function loadSystemRuntimeLogs(limit, level, component) {
  const area = $('#runtimeLogArea');
  area.innerHTML = loadingHtml('正在加载运行日志');
  const params = new URLSearchParams();
  params.set('limit', String(limit || 100));
  if (level) params.set('level', level);
  if (component) params.set('component', component);
  const data = await api(`/api/system/logs?${params.toString()}`);
  const rows = (data && data.logs) || [];
  if (!rows.length) {
    area.innerHTML = emptyHtml('暂无运行日志', '调整级别或组件过滤条件后再试。');
    return;
  }
  const levels = { DEBUG: 'muted', INFO: 'info', WARNING: 'warn', ERROR: 'danger', CRITICAL: 'danger', RAW: 'muted' };
  const rendered = rows.map((item) => ({
    timestamp: `<span class="mono tiny">${esc(formatTime(item.timestamp))}</span>`,
    level: `<span class="badge ${levels[item.level] || 'muted'}">${esc(item.level || '')}</span>`,
    component: `<span class="mono">${esc(item.component || '')}</span>`,
    event: esc(item.event || ''),
    fields: `<details><summary class="tiny">查看字段</summary><pre class="mono tiny">${esc(JSON.stringify(item.fields || {}, null, 2))}</pre></details>`,
  }));
  area.innerHTML = `<div class="tiny muted" style="margin-bottom:6px;">文件：<span class="mono">${esc(data.path || '')}</span></div>` + tableHtml([
    { key: 'timestamp', label: '时间' },
    { key: 'level', label: '级别' },
    { key: 'component', label: '组件' },
    { key: 'event', label: '事件' },
    { key: 'fields', label: '字段' },
  ], rendered);
}

async function loadSystemStatus() {
  $('#statusArea').innerHTML = loadingHtml('正在加载工作区状态');
  const data = await api('/api/system/status');
  const workspace = (data && data.workspace) || {};
  const database = (data && data.database) || {};
  const projects = (data && data.projects) || [];
  const workspaceMetrics = flattenMetrics(workspace).map(([k, v]) => metricCardByLabel(k, v)).join('');
  const databaseMetrics = flattenMetrics(database).map(([k, v]) => metricCardByLabel(k, v)).join('');
  const projectRows = projects.map((project) => {
    const status = project.status && typeof project.status === 'object'
      ? (project.status.index_status || project.status.status)
      : (project.status || project.index_status);
    const counts = project.counts || {};
    const fileCount = counts.files !== undefined ? counts.files
      : (project.files !== undefined ? project.files
        : (project.active_files !== undefined ? project.active_files : ''));
    const symbolCount = counts.symbols !== undefined ? counts.symbols
      : (project.symbols !== undefined ? project.symbols : '');
    return {
      project_id: `<span class="mono">${esc(project.project_id || project.id || '')}</span>`,
      name: esc(project.name || ''),
      root_path: `<span class="mono break">${esc(project.root_path || '')}</span>`,
      status: statusBadge(status),
      files: esc(fileCount),
      symbols: esc(symbolCount),
    };
  });
  $('#statusArea').innerHTML = `
    <div class="detail-section"><h3>工作区</h3>${workspaceMetrics ? `<div class="grid cols-4">${workspaceMetrics}</div>` : emptyHtml('暂无工作区信息', '未返回工作区状态。')}</div>
    <div class="detail-section"><h3>数据库</h3>${databaseMetrics ? `<div class="grid cols-4">${databaseMetrics}</div>` : emptyHtml('暂无数据库信息', '未返回数据库状态。')}</div>
    <div class="detail-section"><h3>项目 <span class="badge">${projects.length}</span></h3>
      ${projects.length ? tableHtml([
        { key: 'project_id', label: '项目 ID' }, { key: 'name', label: '名称' },
        { key: 'root_path', label: '根路径' }, { key: 'status', label: '状态' },
        { key: 'files', label: '文件数', cls: 'num' }, { key: 'symbols', label: '符号数', cls: 'num' },
      ], projectRows) : emptyHtml('暂无项目', '工作区尚未注册项目。')}
    </div>`;
}

/* ---------- 代码浏览：子页懒加载 ---------- */
function ensureCodeTabLoaded() {
  if (!state.activeProjectId) return;
  if (state.codeTab === 'files' && !state.files.length) loadFiles().catch(handleError);
  if (state.codeTab === 'symbols' && !state.symbols.length) loadSymbols('', 50).catch(handleError);
}

function ensureSemanticTabLoaded() {
  if (!state.activeProjectId) return;
  const type = state.semanticTab;
  if (['problem', 'goal', 'module'].includes(type) && !(state.semanticObjects[type] || []).length) {
    loadSemanticObjects(type).catch(handleError);
  }
  if (type === 'tag' && !state.tags.length) {
    const objectType = $('#tagObjectType').value;
    const objectId = $('#tagObjectId').value.trim();
    if (objectId) loadTags(objectType, objectId).catch(handleError);
  }
  if (type === 'annotation' && !state.annotations.length) {
    const objectType = $('#annotationObjectType').value;
    const objectId = $('#annotationObjectId').value.trim();
    if (objectId) loadAnnotations(objectType, objectId).catch(handleError);
  }
}

function ensureSystemTabLoaded() {
  const part = state.systemTab;
  if (part === 'overview') loadSystemOverview().catch(handleError);
  if (part === 'health') loadSystemHealth().catch(handleError);
  if (part === 'audit') loadSystemAudit(50).catch(handleError);
  if (part === 'runtime') loadSystemRuntimeLogs(100, '', '').catch(handleError);
  if (part === 'status') loadSystemStatus().catch(handleError);
}

/* ---------- 事件绑定 ---------- */
function selectCodeTab(tab) {
  const valid = ['search', 'files', 'symbols', 'relations'];
  state.codeTab = valid.includes(tab) ? tab : 'search';
  $$('[data-code-tab]').forEach((b) => b.classList.toggle('active', b.dataset.codeTab === state.codeTab));
  $$('#page-code .tab-panel').forEach((panel) => panel.classList.toggle('active', panel.id === `code-${state.codeTab}`));
}

function selectSemanticTab(tab) {
  const valid = ['problem', 'goal', 'module', 'tag', 'annotation'];
  state.semanticTab = valid.includes(tab) ? tab : 'problem';
  $$('[data-semantic-tab]').forEach((b) => b.classList.toggle('active', b.dataset.semanticTab === state.semanticTab));
  $$('#page-semantic .tab-panel').forEach((panel) => panel.classList.toggle('active', panel.id === `semantic-${state.semanticTab}`));
}

function selectSystemTab(tab) {
  const valid = ['overview', 'health', 'audit', 'runtime', 'status'];
  state.systemTab = valid.includes(tab) ? tab : 'overview';
  $$('[data-system-tab]').forEach((b) => b.classList.toggle('active', b.dataset.systemTab === state.systemTab));
  $$('#page-system .tab-panel').forEach((panel) => panel.classList.toggle('active', panel.id === `system-${state.systemTab}`));
}

function bindNavigation() {
  $$('.nav-item').forEach((button) => {
    button.addEventListener('click', () => navigate(button.dataset.page));
  });
  $$('[data-code-tab]').forEach((button) => {
    button.addEventListener('click', () => {
      selectCodeTab(button.dataset.codeTab);
      ensureCodeTabLoaded();
      history.replaceState(null, '', `#/code/${state.codeTab}`);
    });
  });
  $$('[data-semantic-tab]').forEach((button) => {
    button.addEventListener('click', () => {
      selectSemanticTab(button.dataset.semanticTab);
      ensureSemanticTabLoaded();
      history.replaceState(null, '', `#/semantic/${state.semanticTab}`);
    });
  });
  $$('[data-system-tab]').forEach((button) => {
    button.addEventListener('click', () => {
      selectSystemTab(button.dataset.systemTab);
      ensureSystemTabLoaded();
      history.replaceState(null, '', `#/system/${state.systemTab}`);
    });
  });
  window.addEventListener('hashchange', () => {
    const parsed = parseHash();
    const valid = ['projects', 'code', 'semantic', 'uml', 'context', 'system', 'experiments'];
    navigate(valid.includes(parsed.page) ? parsed.page : 'projects', { sub: parsed.sub, skipHash: true });
  });
}

function bindForms() {
  $('#projectForm').addEventListener('submit', (event) => {
    event.preventDefault();
    registerProject(event.target).catch(handleError);
  });
  $('#searchForm').addEventListener('submit', (event) => {
    event.preventDefault();
    const values = formValues(event.target);
    if (!values.query) { showGlobalError('查询内容不能为空。'); return; }
    runSearch(values.query, values.mode, values.limit).catch(handleError);
  });
  $('#symbolForm').addEventListener('submit', (event) => {
    event.preventDefault();
    const values = formValues(event.target);
    loadSymbols(values.query, values.limit).catch(handleError);
  });
  $('#relationForm').addEventListener('submit', (event) => {
    event.preventDefault();
    const value = $('#relationObjectId').value.trim();
    loadRelationView(value).catch(handleError);
  });
  $('#relationQuickSelect').addEventListener('change', (event) => {
    if (event.target.value) $('#relationObjectId').value = event.target.value;
  });
  $('#fileFilter').addEventListener('input', (event) => {
    state.fileFilter = event.target.value;
    renderFiles();
  });
  $('#auditForm').addEventListener('submit', (event) => {
    event.preventDefault();
    const values = formValues(event.target);
    loadSystemAudit(values.limit).catch(handleError);
  });
  $('#runtimeLogForm').addEventListener('submit', (event) => {
    event.preventDefault();
    const values = formValues(event.target);
    loadSystemRuntimeLogs(values.limit, values.level || '', values.component || '').catch(handleError);
  });
  $('#problemForm').addEventListener('submit', (event) => {
    event.preventDefault();
    createProblem(event.target).catch(handleError);
  });
  $('#goalForm').addEventListener('submit', (event) => {
    event.preventDefault();
    createGoal(event.target).catch(handleError);
  });
  $('#moduleForm').addEventListener('submit', (event) => {
    event.preventDefault();
    createModule(event.target).catch(handleError);
  });
  $('#semanticSearchForm').addEventListener('submit', (event) => {
    event.preventDefault();
    const values = formValues(event.target);
    if (!values.query) { showGlobalError('语义查询内容不能为空。'); return; }
    runSemanticSearch(values.query, values.limit).catch(handleError);
  });
  $('#tagLoadForm').addEventListener('submit', (event) => {
    event.preventDefault();
    const values = formValues(event.target);
    loadTags(values.object_type, values.object_id).catch(handleError);
  });
  $('#tagForm').addEventListener('submit', (event) => {
    event.preventDefault();
    createTag(event.target).catch(handleError);
  });
  $('#annotationLoadForm').addEventListener('submit', (event) => {
    event.preventDefault();
    const values = formValues(event.target);
    loadAnnotations(values.object_type, values.object_id).catch(handleError);
  });
  $('#annotationForm').addEventListener('submit', (event) => {
    event.preventDefault();
    createAnnotation(event.target).catch(handleError);
  });
  $('#contextForm').addEventListener('submit', (event) => {
    event.preventDefault();
    buildContext(event.target).catch(handleError);
  });
  $('#activeProjectSelect').addEventListener('change', (event) => {
    setActiveProject(event.target.value);
  });
  $('#contextProject').addEventListener('change', (event) => {
    if (event.target.value && event.target.value !== state.activeProjectId) {
      setActiveProject(event.target.value, { silent: true });
    }
  });
}

async function createProblem(form) {
  if (!requireActiveProject()) return;
  const values = formValues(form);
  if (!values.title || !values.definition) { showGlobalError('问题标题与定义均为必填项。'); return; }
  const body = {
    title: values.title, definition: values.definition,
    formalization: values.formalization || '', constraints: values.constraints || '',
    human: 'Human', provenance: 'Human', actor: 'Human',
  };
  await withBusy('正在创建问题', () => api(projectPath(state.activeProjectId, '/semantic/problems'), { method: 'POST', body }));
  toast('问题已创建。');
  form.reset();
  await loadSemanticObjects('problem');
}

async function createGoal(form) {
  if (!requireActiveProject()) return;
  const values = formValues(form);
  if (!values.title || !values.description) { showGlobalError('目标标题与描述均为必填项。'); return; }
  const body = {
    title: values.title, description: values.description,
    provenance: values.provenance || 'AI', actor: values.actor || 'AI',
  };
  const data = await withBusy('正在创建目标', () => api(projectPath(state.activeProjectId, '/semantic/goals'), { method: 'POST', body }));
  toast('目标已创建。');
  form.reset();
  await loadSemanticObjects('goal');
  populateSemanticDatalist();
  const created = data && data.object ? data.object : data;
  if (created && created.object_id) toast(`目标 ${created.object_id} 已创建。`);
}

async function createModule(form) {
  if (!requireActiveProject()) return;
  const values = formValues(form);
  if (!values.name || !values.primary_goal_id || !values.function || !values.rationale || !values.trigger || !values.gap || !values.response) {
    showGlobalError('模块名称、主要目标、职责、依据、触发条件、缺口与响应均为必填项。'); return;
  }
  const body = {
    name: values.name,
    function: values.function, description: values.function,
    primary_goal_id: values.primary_goal_id, goal_id: values.primary_goal_id,
    rationale: values.rationale, trigger: values.trigger, gap: values.gap, response: values.response,
    provenance: values.provenance || 'AI', actor: values.actor || 'AI',
  };
  const data = await withBusy('正在创建模块', () => api(projectPath(state.activeProjectId, '/semantic/modules'), { method: 'POST', body }));
  toast('模块已创建。');
  form.reset();
  await loadSemanticObjects('module');
  const created = data && data.object ? data.object : data;
  if (created && created.object_id) {
    await loadSemanticObjects('module');
    toast(`模块 ${created.object_id} 已创建，可点击「查看语义详情」。`);
  }
}

/* 全局点击委托 */
function bindDelegatedActions() {
  document.addEventListener('click', (event) => {
    if (umlSuppressClick) {
      umlSuppressClick = false;
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    const mask = event.target.closest('.modal-mask');
    if (mask && event.target === mask) { closeModal(mask.id); return; }
    const trigger = event.target.closest('[data-action]');
    if (!trigger) return;
    const action = trigger.dataset.action;
    if (action === 'close-modal') { closeModal(trigger.dataset.modal); return; }
    if (action === 'close-guide') { markGuideSeen(); closeModal('guideModal'); return; }
    if (action === 'open-guide') { openGuide(); return; }
    if (action === 'guide-prev') { if (guideStep > 0) guideStep -= 1; renderGuideStep(); return; }
    if (action === 'guide-next') { if (guideStep < GUIDE_STEPS.length - 1) guideStep += 1; renderGuideStep(); return; }
    if (action === 'guide-start' || action === 'guide-finish') {
      markGuideSeen(); closeModal('guideModal'); navigate('projects'); return;
    }
    if (action === 'set-active-project') { setActiveProject(trigger.dataset.id); return; }
    if (action === 'refresh-active-project') { refreshActiveProjectStatus(false).catch(handleError); return; }
    if (action === 'reload-projects') { reloadProjects().catch(handleError); return; }
    if (action === 'scan-project') { scanProject(trigger.dataset.id).catch(handleError); return; }
    if (action === 'code-index') { codeIndexProject(trigger.dataset.id).catch(handleError); return; }
    if (action === 'refresh-project-status') {
      const id = trigger.dataset.id;
      if (id !== state.activeProjectId) setActiveProject(id, { silent: true });
      refreshActiveProjectStatus(false).catch(handleError);
      return;
    }
    if (action === 'open-object') { openObjectDetail(trigger.dataset.id).catch(handleError); return; }
    if (action === 'open-semantic') { openSemanticDetail(trigger.dataset.type, trigger.dataset.id).catch(handleError); return; }
    if (action === 'reload-files') { loadFiles().catch(handleError); return; }
    if (action === 'toggle-deleted-files') {
      state.showDeleted = !state.showDeleted;
      trigger.textContent = state.showDeleted ? '隐藏已删除文件' : '显示已删除文件';
      loadFiles().catch(handleError);
      return;
    }
    if (action === 'reload-semantic') { loadSemanticObjects(trigger.dataset.semanticType).catch(handleError); return; }
    if (action === 'reload-drift') { loadDrift().catch(handleError); return; }
    if (action === 'load-module-proposals') { loadModuleProposals().catch(handleError); return; }
    if (action === 'load-pgmi') { loadPgmi().catch(handleError); return; }
    if (action === 'pgmi-view') {
      state.pgmiView = trigger.dataset.view || 'tree';
      $$('#pgmiViewToggle .seg').forEach((b) => b.classList.toggle('active', b.dataset.view === state.pgmiView));
      if (state.pgmiData) renderPgmi(state.pgmiData);
      return;
    }
    if (action === 'load-project-uml') { loadProjectUml().catch(handleError); return; }
    if (action === 'uml-zoom-in') { zoomUml(trigger.dataset.id, 1.2); return; }
    if (action === 'uml-zoom-out') { zoomUml(trigger.dataset.id, 1 / 1.2); return; }
    if (action === 'uml-zoom-reset') { resetUmlZoom(trigger.dataset.id); return; }
    if (action === 'open-uml-node') { openUmlNode(trigger.dataset.id); return; }
    if (action === 'uml-node-context') { generateUmlNodeContext().catch(handleError); return; }
    if (action === 'uml-start-task') { startUmlModuleTask().catch(handleError); return; }
    if (action === 'uml-complete-task') { completeUmlModuleTask().catch(handleError); return; }
    if (action === 'uml-checkpoint-accept') { decideUmlCheckpoint(trigger.dataset.id, 'accepted').catch(handleError); return; }
    if (action === 'uml-checkpoint-reject') { decideUmlCheckpoint(trigger.dataset.id, 'rejected').catch(handleError); return; }
    if (action === 'uml-open-semantic') { closeModal('umlNodeModal'); openSemanticDetail(trigger.dataset.type, trigger.dataset.id).catch(handleError); return; }
    if (action === 'uml-open-object') { closeModal('umlNodeModal'); openObjectDetail(trigger.dataset.id).catch(handleError); return; }
    if (action === 'edit-tag') { openTagEditor(trigger.dataset.id); return; }
    if (action === 'edit-annotation') { openAnnotationEditor(trigger.dataset.id); return; }
    if (action === 'reload-system') {
      const part = trigger.dataset.systemPart;
      if (part === 'overview') loadSystemOverview().catch(handleError);
      if (part === 'health') loadSystemHealth().catch(handleError);
      if (part === 'runtime') loadSystemRuntimeLogs(100, '', '').catch(handleError);
      if (part === 'status') loadSystemStatus().catch(handleError);
      return;
    }
    if (action === 'toggle-raw') {
      const target = document.getElementById(trigger.dataset.target);
      if (target) target.hidden = !target.hidden;
      return;
    }
    if (action === 'copy-raw') {
      const target = document.getElementById(trigger.dataset.target);
      if (!target) return;
      copyText(target.textContent || '').then(() => toast('已复制到剪贴板。')).catch((error) => showGlobalError(error.message));
      return;
    }
  });
  document.addEventListener('wheel', handleUmlWheel, { passive: false });
  document.addEventListener('pointerdown', handleUmlPointerDown);
  document.addEventListener('pointermove', handleUmlPointerMove);
  document.addEventListener('pointerup', handleUmlPointerUp);
  document.addEventListener('pointercancel', handleUmlPointerUp);
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      $$('.modal-mask.open').forEach((mask) => closeModal(mask.id));
    }
  });
  document.addEventListener('submit', (event) => {
    if (event.target && event.target.id && event.target.id.endsWith('EditForm')) event.preventDefault();
  });
}

/* ==================================================================
 * 实验 (Experiments)
 *
 * 这一部分只调用 /api/console/experiments/*，不直接读取 SQLite。
 * 关键实验不变量在这里可见但不在这里实现：
 *   - Task Prompt 由 Task Card 固定，Baseline / Workspace 使用同一段文本；
 *   - Workspace ON / OFF 由运行器控制工具权限，UI 不修改 Prompt。
 * ================================================================== */
const EXPERIMENT_TABS = ['list', 'run', 'overview', 'tasks', 'run-detail', 'analysis'];

const CONDITION_LABELS = {
  baseline: 'Baseline（Workspace OFF）',
  workspace: 'Workspace（ON）',
};

const EVENT_TYPE_LABELS = {
  RunStarted: 'Run 开始',
  ContextRequested: 'Context 请求',
  ContextReturned: 'Context 返回',
  ToolCallStarted: '工具调用开始',
  ToolCallFinished: '工具调用结束',
  FileRead: '读取文件',
  FileChanged: '文件变更',
  CommandIssued: '发出命令',
  CommandFinished: '命令结束',
  TestStarted: '测试开始',
  TestFinished: '测试结束',
  Error: '错误',
  RunFinished: 'Run 结束',
  WorkspaceAccessDenied: 'Workspace 访问被拒绝',
};

const EVENT_TYPE_CLASSES = {
  Error: 'danger',
  WorkspaceAccessDenied: 'warn',
  FileChanged: 'info',
  TestStarted: 'info',
  TestFinished: 'ok',
  RunStarted: 'muted',
  RunFinished: 'ok',
};

const VERDICT_CLASSES = {
  cost_reduction: 'ok',
  success_improvement: 'ok',
  no_significant_change: 'muted',
  cost_regression: 'warn',
  regression: 'danger',
  efficiency_gain_with_success_regression: 'danger',
  insufficient_data: 'muted',
};

const LAYER1_ORDER = [
  'success_rate', 'total_tokens', 'input_tokens', 'output_tokens',
  'tool_calls', 'steps', 'duration_ms', 'cost',
];

const DERIVED_ORDER = ['cost_per_success', 'tokens_per_success', 'steps_per_success', 'tool_calls_per_success'];

const MECHANISM_LABELS = {
  context_requests: 'Context 请求次数',
  context_tokens: 'Context Token',
  context_items: 'Context 条目数',
  workspace_objects_retrieved: '检出的 Workspace 对象数',
  workspace_access_denied: 'Workspace 访问被拒次数',
  files_read: '读取的不同文件数',
  file_read_events: '读文件事件数',
  direct_file_reads: '直接文件系统读取',
  gateway_file_reads: '经 Gateway 读取',
  repeated_reads: '重复读取次数',
  search_calls: '搜索调用次数',
  files_changed: '修改的文件数',
  tool_calls: '工具调用次数',
  steps: '步数',
  total_tokens: '总 Token',
  duration_ms: '耗时（ms）',
  errors: '错误事件数',
  recovery_attempts: '错误后恢复尝试',
  tests: '测试运行次数',
  test_failures: '测试失败次数',
  test_retries: '测试重试次数',
};

function experimentPath(experimentId, suffix) {
  const base = '/api/console/experiments';
  if (!experimentId) return base;
  return `${base}/${encodeURIComponent(experimentId)}${suffix || ''}`;
}

function experimentSubPath(experimentId, tail) {
  return `${experimentPath(experimentId)}/${tail}`;
}

/* ---------- 数值格式 ---------- */
function fmtNumber(value, digits) {
  if (value === null || value === undefined || value === '') return '—';
  const number = Number(value);
  if (!Number.isFinite(number)) return '—';
  return number.toLocaleString('zh-CN', { maximumFractionDigits: digits === undefined ? 2 : digits });
}

function fmtSigned(value, digits) {
  if (value === null || value === undefined) return 'n/a';
  const number = Number(value);
  if (!Number.isFinite(number)) return 'n/a';
  const text = number.toFixed(digits === undefined ? 2 : digits);
  return number >= 0 ? `+${text}` : text;
}

function fmtRelative(value) {
  if (value === null || value === undefined) return 'n/a';
  const number = Number(value) * 100;
  if (!Number.isFinite(number)) return 'n/a';
  return `${number >= 0 ? '+' : ''}${number.toFixed(2)}%`;
}

function fmtCI(metric) {
  if (!metric) return 'n/a';
  if (metric.relative_lower_ci === null || metric.relative_lower_ci === undefined) return 'n/a';
  return `[${fmtRelative(metric.relative_lower_ci)}, ${fmtRelative(metric.relative_upper_ci)}]`;
}

function fmtDistribution(dist) {
  if (!dist || !dist.length) return '—';
  return dist.map((item) => fmtNumber(item, 2)).join(' · ');
}

function successBadge(run) {
  if (run.success) return '<span class="badge ok">通过</span>';
  const reason = run.failure_reason ? ` title="${esc(run.failure_reason)}"` : '';
  return `<span class="badge danger"${reason}>失败</span>`;
}

function conditionBadge(condition) {
  return condition === 'workspace'
    ? '<span class="badge info">Workspace ON</span>'
    : '<span class="badge muted">Workspace OFF</span>';
}

/* ---------- 实验列表 ---------- */
async function loadExperiments(options) {
  const opts = options || {};
  const data = await api('/api/console/experiments');
  state.experimentDefaults = data.defaults || null;
  state.experimentSummary = data.summary || null;
  state.experiments = data.experiments || [];
  if (!state.activeExperimentId
      || !state.experiments.some((item) => item.experiment_id === state.activeExperimentId)) {
    state.activeExperimentId = state.experiments.length ? state.experiments[0].experiment_id : null;
  }
  persistActiveExperiment();
  populateExperimentSelect();
  renderExperiments();
  renderExperimentCache();
  renderExperimentDefaults();
}

function persistActiveExperiment() {
  try {
    if (state.activeExperimentId) localStorage.setItem('workspaceConsole.activeExperiment', state.activeExperimentId);
    else localStorage.removeItem('workspaceConsole.activeExperiment');
  } catch (error) { /* 忽略本地存储错误 */ }
}

function populateExperimentSelect() {
  const select = $('#activeExperimentSelect');
  if (!select) return;
  select.innerHTML = '<option value="">未选择实验</option>' + state.experiments.map((item) =>
    `<option value="${esc(item.experiment_id)}">${esc(item.name)}（${esc(item.experiment_id)}）</option>`
  ).join('');
  select.value = state.activeExperimentId || '';
}

function renderExperimentDefaults() {
  const defaults = state.experimentDefaults;
  if (!defaults) return;
  const repository = $('#experimentRepository');
  if (repository && !repository.value && defaults.repository_suggestion) repository.value = defaults.repository_suggestion;
  const model = $('#experimentModel');
  if (model && defaults.default_model) model.value = defaults.default_model;
  const repeat = $('#experimentRepeat');
  if (repeat && defaults.default_repeat_count) repeat.value = defaults.default_repeat_count;
  const runRepeat = $('#runRepeat');
  if (runRepeat && defaults.default_repeat_count) runRepeat.value = defaults.default_repeat_count;
  const seed = $('#runSeed');
  if (seed && defaults.default_analyzer_seed) seed.value = defaults.default_analyzer_seed;
  const resamples = $('#analyzerResamples');
  if (resamples && defaults.default_resamples) resamples.value = defaults.default_resamples;
  const confidence = $('#analyzerConfidence');
  if (confidence && defaults.default_confidence) confidence.value = defaults.default_confidence;
  const hint = $('#runExperimentHint');
  if (hint && defaults.reference_fixture_note) hint.textContent = defaults.reference_fixture_note;
}

function renderExperimentCache() {
  const area = $('#experimentCacheArea');
  if (!area) return;
  const defaults = state.experimentDefaults || {};
  const summary = state.experimentSummary || {};
  const todo = (defaults.todo || []).map((item) => `<li>${esc(item)}</li>`).join('');
  area.innerHTML = kvHtml([
    ['工作区根目录', `<span class="mono break">${esc(defaults.workspace_root || '')}</span>`],
    ['正式 Index 数据库', `<span class="mono break">${esc(defaults.index_database || '')}</span>`],
    ['Debug Cache', `<span class="mono break">${esc(defaults.debug_cache || '')}</span>`],
    ['沙箱目录', `<span class="mono break">${esc(defaults.sandbox_root || '')}</span>`],
    ['工作区 Git Commit', `<span class="mono">${esc(defaults.workspace_git_commit || '未检测到')}</span>`],
    ['Debug Cache Schema', esc(String(summary.cache_schema_version || ''))],
    ['实验 / Run / Trace', `${fmtNumber(summary.experiment_count, 0)} / ${fmtNumber(summary.run_count, 0)} / ${fmtNumber(summary.trace_event_count, 0)}`],
    ['尚未实现（明确 TODO）', todo ? `<ul class="tiny" style="margin:0;padding-left:18px;">${todo}</ul>` : ''],
  ]);
}

function renderExperiments() {
  const area = $('#experimentsArea');
  const badge = $('#experimentsCountBadge');
  if (badge) badge.textContent = `${state.experiments.length} 个`;
  if (!area) return;
  if (!state.experiments.length) {
    area.innerHTML = emptyHtml('尚无实验', '展开「新建实验」创建第一个 A/B 对照实验。');
    return;
  }
  const rows = state.experiments.map((item) => {
    const counts = item.counts || {};
    const analysis = item.latest_analysis;
    return {
      experiment_id: `<span class="mono">${esc(item.experiment_id)}</span>`,
      name: `<div>${esc(item.name)}</div><div class="tiny muted break">${esc(item.description || '')}</div>`,
      counts: `${fmtNumber(counts.tasks, 0)} / ${fmtNumber(counts.runs, 0)} / ${fmtNumber(counts.trace_events, 0)}`,
      commit: `<span class="mono tiny">${esc(shortHash(item.git_commit) || '未钉住')}</span>`,
      status: statusBadge(item.status),
      verdict: analysis
        ? `<span class="badge ${VERDICT_CLASSES[analysis.verdict] || 'muted'}">${esc(analysis.verdict_label || analysis.verdict)}</span>`
        : '<span class="muted tiny">尚无分析</span>',
      created: esc(formatTime(item.created_at)),
      actions: `<div class="btn-row"><button type="button" class="btn small" data-action="select-experiment" data-id="${esc(item.experiment_id)}">设为当前</button>`
        + `<button type="button" class="btn small danger" data-action="delete-experiment" data-id="${esc(item.experiment_id)}">删除</button></div>`,
    };
  });
  area.innerHTML = tableHtml([
    { key: 'experiment_id', label: 'Experiment' },
    { key: 'name', label: '名称 / 描述' },
    { key: 'counts', label: 'Task / Run / Trace', cls: 'num' },
    { key: 'commit', label: 'Git Commit' },
    { key: 'status', label: 'Status' },
    { key: 'verdict', label: '最近结论' },
    { key: 'created', label: 'Created' },
    { key: 'actions', label: '操作' },
  ], rows);
}

/* ---------- 当前实验 ---------- */
async function setActiveExperiment(experimentId, options) {
  const opts = options || {};
  state.activeExperimentId = experimentId || null;
  state.activeRunId = null;
  state.activeRunTrace = null;
  state.taskDetail = null;
  persistActiveExperiment();
  populateExperimentSelect();
  renderExperiments();
  renderTaskCards();
  renderVerdict();
  renderOverviewMetrics();
  renderDerivedMetrics();
  renderReproducibility();
  renderTaskComparison();
  renderRunList();
  renderRunTimeline();
  renderMechanism();
  if (!opts.silent) await refreshActiveExperiment();
}

async function refreshActiveExperiment() {
  if (!state.activeExperimentId) {
    state.experimentDetail = null;
    renderTaskCards();
    return;
  }
  state.experimentDetail = await api(experimentPath(state.activeExperimentId));
  state.experimentRuns = (state.experimentDetail.counts
    ? await api(experimentSubPath(state.activeExperimentId, 'runs')).then((data) => data.runs || [])
    : []);
  renderTaskCards();
  renderVerdict();
  renderOverviewMetrics();
  renderDerivedMetrics();
  renderReproducibility();
  renderTaskComparison();
  renderRunList();
  renderMechanism();
}

function renderTaskCards() {
  const area = $('#taskCardsArea');
  if (!area) return;
  const detail = state.experimentDetail;
  if (!state.activeExperimentId) {
    area.innerHTML = emptyHtml('尚未选择实验', '请先选择当前实验。');
    return;
  }
  if (!detail) { area.innerHTML = loadingHtml('正在加载 Task Card'); return; }
  const tasks = detail.tasks || [];
  if (!tasks.length) {
    area.innerHTML = emptyHtml('尚无 Task Card', '在下方「新建 Task Card」中固定任务文本。');
    return;
  }
  area.innerHTML = tasks.map((task) => `
    <div class="sem-item">
      <div class="sem-head">
        <span class="sem-title">${esc(task.title)}</span>
        <span class="badge">${esc(task.task_id)}</span>
        <span class="badge muted">${esc(task.category || 'general')}</span>
        <span class="badge muted">${esc(task.difficulty || 'medium')}</span>
        ${task.has_reference_plan ? '<span class="badge warn">含参考夹具计划</span>' : ''}
      </div>
      <div class="tiny muted">prompt_hash <span class="mono">${esc((task.prompt_hash || '').slice(0, 16))}…</span>（Baseline 与 Workspace 必须一致）</div>
      <pre class="code" style="margin-top:8px;max-height:220px;">${esc(task.prompt)}</pre>
      ${task.acceptance_criteria ? `<div class="tiny muted" style="margin-top:6px;">验收：${esc(task.acceptance_criteria)}</div>` : ''}
    </div>`).join('');
}

/* ---------- 运行实验 ---------- */
function setWorkspaceMode(mode) {
  if (!['off', 'on', 'both'].includes(mode)) return;
  state.runWorkspaceMode = mode;
  $$('#workspaceModeGroup .seg').forEach((button) => button.classList.toggle('active', button.dataset.mode === mode));
  const hint = $('#workspaceModeHint');
  if (hint) {
    hint.textContent = mode === 'off'
      ? '只运行 Baseline：Agent 不得访问 Workspace Context API。'
      : mode === 'on'
        ? '只运行 Workspace：Agent 可以使用 Workspace Context API 与 Context Engine。'
        : '自动为每个 Task 运行 Baseline × N 与 Workspace × N，并自动生成配对关系。';
  }
}

function setDebugMode(mode) {
  if (!['on', 'off'].includes(mode)) return;
  state.runDebugMode = mode;
  $$('#debugModeGroup .seg').forEach((button) => button.classList.toggle('active', button.dataset.mode === mode));
}

async function runExperiment() {
  if (!state.activeExperimentId) { showGlobalError('请先选择或创建一个实验。'); return; }
  const body = {
    workspace_mode: state.runWorkspaceMode,
    debug_mode: state.runDebugMode,
    repeat_count: Math.max(1, Number($('#runRepeat').value) || 1),
    seed: Number($('#runSeed').value) || 0,
    max_steps: Math.max(1, Number($('#runMaxSteps').value) || 40),
  };
  const command = ($('#runAgentCommand').value || '').trim();
  if (command) body.agent_command = command.split(/\s+/);
  const area = $('#runExperimentResult');
  area.innerHTML = loadingHtml('正在运行实验：每个 Task 依次执行选定的 Workspace 条件');
  const summary = await withBusy('正在运行实验', () =>
    api(experimentSubPath(state.activeExperimentId, 'run'), { method: 'POST', body }));
  renderRunSummary(summary);
  toast(`实验完成：${summary.run_count} 个 Run。`);
  await loadExperiments({ silent: true });
  await refreshActiveExperiment();
}

function renderRunSummary(summary) {
  const area = $('#runExperimentResult');
  if (!area || !summary) return;
  const runs = summary.runs || [];
  const rows = runs.map((run) => ({
    task: `<span class="mono">${esc(run.task_id)}</span>`,
    condition: conditionBadge(run.condition),
    attempt: fmtNumber(run.attempt, 0),
    success: run.success ? '<span class="badge ok">通过</span>' : '<span class="badge danger">失败</span>',
    test: esc(run.test_result),
    tokens: fmtNumber(run.total_tokens, 0),
    tools: fmtNumber(run.tool_calls, 0),
    steps: fmtNumber(run.steps, 0),
    duration: fmtNumber(run.duration_ms, 1),
  }));
  const analysis = summary.analysis || {};
  area.innerHTML = `
    <div class="notice info">
      运行完成：executor=<span class="mono">${esc(summary.executor || '')}</span>，
      Workspace=${esc(summary.workspace_setting)}，Debug=${esc(summary.debug_setting)}，
      pinned commit=<span class="mono">${esc(shortHash(summary.pinned_commit) || '未钉住')}</span>
      ${analysis.verdict ? `；自动分析结论：<strong>${esc(analysis.verdict_label || analysis.verdict)}</strong>` : ''}
    </div>
    ${tableHtml([
      { key: 'task', label: 'Task' },
      { key: 'condition', label: '条件' },
      { key: 'attempt', label: '#' },
      { key: 'success', label: '成功' },
      { key: 'test', label: '测试' },
      { key: 'tokens', label: 'Total Token', cls: 'num' },
      { key: 'tools', label: '工具调用', cls: 'num' },
      { key: 'steps', label: '步数', cls: 'num' },
      { key: 'duration', label: '耗时(ms)', cls: 'num' },
    ], rows)}`;
}

/* ---------- 第一层：对照概览 ---------- */
function latestAnalysis() {
  return state.experimentDetail ? state.experimentDetail.latest_analysis : null;
}

function renderVerdict() {
  const area = $('#verdictArea');
  if (!area) return;
  if (!state.activeExperimentId) { area.innerHTML = emptyHtml('尚未选择实验', '请先选择当前实验。'); return; }
  const analysis = latestAnalysis();
  if (!analysis) {
    area.innerHTML = emptyHtml('尚无分析结果', '运行一次 BOTH 对照实验，或点击「重新分析」。');
    return;
  }
  const cls = VERDICT_CLASSES[analysis.verdict] || 'muted';
  const notes = (analysis.notes || []).map((note) => `<li>${esc(note)}</li>`).join('');
  area.innerHTML = `
    <div class="verdict">
      <span class="badge ${cls}" style="font-size:14px;">${esc(analysis.verdict_label || analysis.verdict)}</span>
      <span class="tiny muted">分析 ${esc(formatTime(analysis.created_at))} ·
        配对 ${fmtNumber(analysis.pair_count, 0)} 组 ·
        Resamples ${fmtNumber(analysis.resamples, 0)} ·
        Confidence ${fmtNumber(analysis.confidence_level * 100, 1)}% ·
        统计量 ${esc(analysis.layer1 && analysis.layer1.statistic ? analysis.layer1.statistic : 'mean')}</span>
    </div>
    ${notes ? `<ul class="small" style="margin:8px 0 0;padding-left:18px;">${notes}</ul>` : ''}`;
}

function compareRow(label, baselineText, workspaceText, metric) {
  const baseline = metric && metric.baseline ? metric.baseline.mean : null;
  const workspace = metric && metric.workspace ? metric.workspace.mean : null;
  const max = Math.max(Math.abs(Number(baseline) || 0), Math.abs(Number(workspace) || 0), 1e-9);
  const baselineWidth = metric && metric.unit === 'ratio' ? (Number(baseline) || 0) * 100 : (Number(baseline) || 0) / max * 100;
  const workspaceWidth = metric && metric.unit === 'ratio' ? (Number(workspace) || 0) * 100 : (Number(workspace) || 0) / max * 100;
  const delta = metric ? metric.delta : null;
  const deltaClass = delta === null || delta === undefined ? 'muted'
    : (metric && metric.direction === 'higher_is_better'
      ? (delta > 0 ? 'delta-good' : (delta < 0 ? 'delta-bad' : 'muted'))
      : (delta < 0 ? 'delta-good' : (delta > 0 ? 'delta-bad' : 'muted')));
  return `
    <div class="compare">
      <div class="compare-head">
        <span class="compare-title">${esc(label)}</span>
        <span class="compare-delta ${deltaClass}">
          Δ ${esc(fmtSigned(delta, 2))}
          <span class="muted">（相对变化 ${esc(fmtRelative(metric ? metric.relative_change : null))}；95% CI ${esc(fmtCI(metric))}）</span>
        </span>
      </div>
      <div class="compare-row">
        <span class="compare-tag">Baseline</span>
        <span class="compare-track"><span class="compare-bar baseline" style="width:${Math.max(1, Math.min(100, baselineWidth))}%"></span></span>
        <span class="compare-value">${esc(baselineText)}</span>
      </div>
      <div class="compare-row">
        <span class="compare-tag">Workspace</span>
        <span class="compare-track"><span class="compare-bar workspace" style="width:${Math.max(1, Math.min(100, workspaceWidth))}%"></span></span>
        <span class="compare-value">${esc(workspaceText)}</span>
      </div>
      ${metric ? `<div class="compare-stats tiny muted">
        样本 n=${fmtNumber(metric.baseline ? metric.baseline.n : 0, 0)}（配对）·
        Baseline 均值 ${fmtNumber(metric.baseline ? metric.baseline.mean : null)} / 中位数 ${fmtNumber(metric.baseline ? metric.baseline.median : null)}
        / 标准差 ${fmtNumber(metric.baseline ? metric.baseline.stdev : null)} / 方差 ${fmtNumber(metric.baseline ? metric.baseline.variance : null)} ·
        Workspace 均值 ${fmtNumber(metric.workspace ? metric.workspace.mean : null)} / 中位数 ${fmtNumber(metric.workspace ? metric.workspace.median : null)}
        / 标准差 ${fmtNumber(metric.workspace ? metric.workspace.stdev : null)} / 方差 ${fmtNumber(metric.workspace ? metric.workspace.variance : null)}
      </div>
      <div class="compare-stats tiny muted">
        分布 Baseline: ${esc(fmtDistribution(metric && metric.baseline ? metric.baseline.distribution : null))}
        ｜ Workspace: ${esc(fmtDistribution(metric && metric.workspace ? metric.workspace.distribution : null))}
      </div>` : ''}
    </div>`;
}

function renderOverviewMetrics() {
  const area = $('#overviewMetricsArea');
  if (!area) return;
  const analysis = latestAnalysis();
  if (!analysis || !analysis.layer1) {
    area.innerHTML = emptyHtml('尚无指标', '完成一次 BOTH 对照实验后即可看到结果。');
    return;
  }
  const metrics = analysis.layer1.metrics || {};
  const blocks = LAYER1_ORDER.filter((key) => metrics[key]).map((key) => {
    const metric = metrics[key];
    if (key === 'success_rate') {
      const baselineText = `${fmtNumber(metric.baseline_percent)}%`;
      const workspaceText = `${fmtNumber(metric.workspace_percent)}%`;
      return compareRow(`${metric.label}（成功率单独处理，先于成本解读）`, baselineText, workspaceText, metric);
    }
    const unit = key === 'cost' ? '' : '';
    return compareRow(metric.label, `${fmtNumber(metric.baseline ? metric.baseline.mean : null)}${unit}`,
      `${fmtNumber(metric.workspace ? metric.workspace.mean : null)}${unit}`, metric);
  });
  const pairing = analysis.layer1.pairing || {};
  area.innerHTML = `
    <div class="tiny muted" style="margin-bottom:10px;">
      配对策略：${esc(pairing.strategy || '')} ·
      配对 ${fmtNumber(pairing.pairs, 0)} 组 ·
      已配对 Task：${esc((pairing.paired_tasks || []).join(', ') || '无')}
      ${(pairing.unpaired_tasks || []).length ? ` · <span class="badge warn">未配对：${esc(pairing.unpaired_tasks.join(', '))}</span>` : ''}
    </div>
    ${blocks.join('')}`;
}

function renderDerivedMetrics() {
  const area = $('#derivedMetricsArea');
  if (!area) return;
  const analysis = latestAnalysis();
  if (!analysis || !analysis.layer1 || !analysis.layer1.derived) {
    area.innerHTML = emptyHtml('尚无派生指标', '派生指标按「每个成功任务」归一化，需要至少一次成功运行。');
    return;
  }
  const derived = analysis.layer1.derived;
  const rows = DERIVED_ORDER.filter((key) => derived[key]).map((key) => {
    const metric = derived[key];
    return {
      name: esc(metric.label || key),
      baseline: fmtNumber(metric.baseline),
      workspace: fmtNumber(metric.workspace),
      delta: esc(fmtSigned(metric.delta, 4)),
      relative: esc(fmtRelative(metric.relative_change)),
      ci: `${esc(fmtRelative(metric.relative_lower_ci))} ~ ${esc(fmtRelative(metric.relative_upper_ci))}`,
    };
  });
  area.innerHTML = rows.length
    ? tableHtml([
      { key: 'name', label: '指标' },
      { key: 'baseline', label: 'Baseline', cls: 'num' },
      { key: 'workspace', label: 'Workspace', cls: 'num' },
      { key: 'delta', label: 'Δ', cls: 'num' },
      { key: 'relative', label: '相对变化', cls: 'num' },
      { key: 'ci', label: '95% CI', cls: 'num' },
    ], rows)
    : emptyHtml('没有可用派生指标', '需要至少一个成功 Run 才能计算「每个成功任务」指标。');
}

async function reloadReproducibility() {
  if (!state.activeExperimentId) { showGlobalError('请先选择实验。'); return; }
  const data = await withBusy('正在校验受控变量', () =>
    api(experimentSubPath(state.activeExperimentId, 'reproducibility')));
  renderReproducibility(data);
}

function renderReproducibility(provided) {
  const area = $('#reproducibilityArea');
  if (!area) return;
  const analysis = latestAnalysis();
  const data = provided || (analysis ? analysis.reproducibility : null);
  if (!data) { area.innerHTML = emptyHtml('尚未校验', '运行实验后会自动校验受控变量。'); return; }
  const checks = (data.checks || []).map((check) => ({
    name: `<span class="mono">${esc(check.name)}</span>`,
    ok: check.ok ? '<span class="badge ok">OK</span>' : '<span class="badge danger">不一致</span>',
    detail: esc(check.detail || ''),
  }));
  area.innerHTML = `
    <div class="notice ${data.verified ? 'ok' : 'warn'}">
      ${data.verified
        ? '受控变量校验通过：Baseline 与 Workspace 之间唯一变化的是 Workspace 是否可用。'
        : '受控变量校验未通过：请先修正不一致项，再解读任何成本差异。'}
    </div>
    ${tableHtml([
      { key: 'name', label: '校验项' },
      { key: 'ok', label: '结果' },
      { key: 'detail', label: '说明' },
    ], checks)}`;
}

/* ---------- 任务对照 ---------- */
async function loadTaskComparison() {
  if (!state.activeExperimentId) { renderTaskComparison(); return; }
  state.experimentTasks = await withBusy('正在加载任务对照', () =>
    api(experimentSubPath(state.activeExperimentId, 'tasks')));
  renderTaskComparison();
}

function renderTaskComparison() {
  const area = $('#taskComparisonArea');
  if (!area) return;
  if (!state.activeExperimentId) { area.innerHTML = emptyHtml('尚未选择实验', '请先选择当前实验。'); return; }
  const data = state.experimentTasks;
  if (!data) { area.innerHTML = emptyHtml('尚未加载任务对照', '点击「刷新」或运行一次实验。'); return; }
  const tasks = data.tasks || [];
  if (!tasks.length) { area.innerHTML = emptyHtml('尚无任务对照', '运行一次 BOTH 实验后会自动生成配对结果。'); return; }
  const rows = tasks.map((task) => {
    const baseline = task.baseline || {};
    const workspace = task.workspace || {};
    const delta = task.delta || {};
    const relative = task.relative_change || {};
    const success = task.success || {};
    return {
      task: `<span class="mono">${esc(task.task_id)}</span><div class="tiny muted">${esc(task.title || '')}</div>`,
      baseline: `${fmtNumber(baseline.success_rate ? baseline.success_rate.mean * 100 : null, 0)}% / ${fmtNumber(baseline.total_tokens ? baseline.total_tokens.mean : null, 0)} tok / ${fmtNumber(baseline.tool_calls ? baseline.tool_calls.mean : null, 0)} tools`,
      workspace: `${fmtNumber(workspace.success_rate ? workspace.success_rate.mean * 100 : null, 0)}% / ${fmtNumber(workspace.total_tokens ? workspace.total_tokens.mean : null, 0)} tok / ${fmtNumber(workspace.tool_calls ? workspace.tool_calls.mean : null, 0)} tools`,
      tokenDelta: `${esc(fmtSigned(delta.total_tokens, 1))}<div class="tiny muted">${esc(fmtRelative(relative.total_tokens))}</div>`,
      toolDelta: `${esc(fmtSigned(delta.tool_calls, 1))}<div class="tiny muted">${esc(fmtRelative(relative.tool_calls))}</div>`,
      timeDelta: `${esc(fmtSigned(delta.duration_ms, 1))}<div class="tiny muted">${esc(fmtRelative(relative.duration_ms))}</div>`,
      success: task.unpaired
        ? '<span class="badge warn">未配对</span>'
        : `${fmtNumber(success.baseline !== undefined ? success.baseline * 100 : null, 0)}% → ${fmtNumber(success.workspace !== undefined ? success.workspace * 100 : null, 0)}%`,
      pairs: fmtNumber(task.pair_count, 0),
      __action: 'open-task',
      __actionId: task.task_id,
      __rowClass: 'clickable',
    };
  });
  area.innerHTML = tableHtml([
    { key: 'task', label: 'Task' },
    { key: 'baseline', label: 'Baseline（成功率 / Token / 工具）' },
    { key: 'workspace', label: 'Workspace（成功率 / Token / 工具）' },
    { key: 'tokenDelta', label: 'Token Δ', cls: 'num' },
    { key: 'toolDelta', label: 'Tool Δ', cls: 'num' },
    { key: 'timeDelta', label: 'Time Δ', cls: 'num' },
    { key: 'success', label: 'Success' },
    { key: 'pairs', label: '配对', cls: 'num' },
  ], rows);
}

async function openTaskDetail(taskId) {
  if (!state.activeExperimentId) { showGlobalError('请先选择实验。'); return; }
  state.taskDetail = await withBusy('正在加载 Task 详情', () =>
    api(experimentSubPath(state.activeExperimentId, `tasks/${encodeURIComponent(taskId)}`)));
  renderTaskDetail();
}

function renderTaskDetail() {
  const area = $('#taskDetailArea');
  if (!area) return;
  const data = state.taskDetail;
  if (!data) { area.innerHTML = emptyHtml('尚未选择 Task', '在上方表格中点击一行。'); return; }
  const task = data.task || {};
  const runs = data.runs || [];
  const rows = runs.map((run) => ({
    run: `<span class="mono">${esc(run.run_id)}</span>`,
    condition: conditionBadge(run.condition),
    attempt: fmtNumber(run.attempt, 0),
    success: successBadge(run),
    test: esc(run.test_result),
    tokens: fmtNumber(run.total_tokens, 0),
    tools: fmtNumber(run.tool_calls, 0),
    steps: fmtNumber(run.steps, 0),
    duration: fmtNumber(run.duration_ms, 1),
    changed: esc((run.changed_files || []).join(', ') || '—'),
    trace: `<button type="button" class="btn small" data-action="open-run" data-id="${esc(run.run_id)}">查看轨迹</button>`,
  }));
  const hashes = (data.prompt_hashes || []).map((hash) => `<span class="mono tiny">${esc(String(hash).slice(0, 16))}…</span>`).join(' ');
  const baselineRuns = runs.filter((run) => run.condition === 'baseline');
  const workspaceRuns = runs.filter((run) => run.condition === 'workspace');
  const canCompare = baselineRuns.length > 0 && workspaceRuns.length > 0;
  const compareArea = $('#taskTraceCompareArea');
  if (compareArea) compareArea.innerHTML = '';
  area.innerHTML = `
    <div class="sem-item">
      <div class="sem-head">
        <span class="sem-title">${esc(task.title || '')}</span>
        <span class="badge">${esc(task.task_id || '')}</span>
        ${(data.prompt_hashes || []).length > 1 ? '<span class="badge danger">Prompt 不一致</span>' : '<span class="badge ok">Prompt 一致</span>'}
        ${canCompare
          ? `<button type="button" class="btn small" data-action="compare-task-traces" data-id="${esc(task.task_id || '')}">对照 Baseline / Workspace 轨迹</button>`
          : '<span class="badge warn">两个条件各需至少一次运行才能对照轨迹</span>'}
      </div>
      <div class="tiny muted">prompt_hash：${hashes}</div>
      <pre class="code" style="margin-top:8px;max-height:200px;">${esc(task.prompt || '')}</pre>
    </div>
    ${rows.length ? tableHtml([
      { key: 'run', label: 'Run' },
      { key: 'condition', label: '条件' },
      { key: 'attempt', label: '#' },
      { key: 'success', label: '成功' },
      { key: 'test', label: '测试' },
      { key: 'tokens', label: 'Token', cls: 'num' },
      { key: 'tools', label: '工具', cls: 'num' },
      { key: 'steps', label: '步数', cls: 'num' },
      { key: 'duration', label: '耗时(ms)', cls: 'num' },
      { key: 'changed', label: '修改文件' },
      { key: 'trace', label: '轨迹' },
    ], rows) : emptyHtml('该 Task 还没有 Run', '点击「运行实验」。')}`;
}

/* ---------- Run 与 Timeline ---------- */
async function loadRuns() {
  if (!state.activeExperimentId) { renderRunList(); return; }
  const data = await withBusy('正在加载 Run 列表', () =>
    api(experimentSubPath(state.activeExperimentId, 'runs')));
  state.experimentRuns = data.runs || [];
  renderRunList();
}

function renderRunList() {
  const area = $('#runListArea');
  if (!area) return;
  if (!state.activeExperimentId) { area.innerHTML = emptyHtml('尚未选择实验', '请先选择当前实验。'); return; }
  const runs = state.experimentRuns || [];
  if (!runs.length) { area.innerHTML = emptyHtml('尚无 Run', '运行一次实验后即可查看。'); return; }
  const rows = runs.map((run) => ({
    run: `<span class="mono">${esc(run.run_id)}</span>`,
    task: `<span class="mono">${esc(run.task_id)}</span>`,
    condition: conditionBadge(run.condition),
    attempt: fmtNumber(run.attempt, 0),
    success: successBadge(run),
    test: esc(run.test_result),
    tokens: `${fmtNumber(run.input_tokens, 0)} / ${fmtNumber(run.output_tokens, 0)} / ${fmtNumber(run.total_tokens, 0)}`,
    tools: fmtNumber(run.tool_calls, 0),
    steps: fmtNumber(run.steps, 0),
    duration: fmtNumber(run.duration_ms, 1),
    trace: `${fmtNumber(run.trace_event_count, 0)} 条`,
    debug: run.debug_config && run.debug_config.enabled ? '<span class="badge ok">ON</span>' : '<span class="badge muted">OFF</span>',
    open: `<button type="button" class="btn small" data-action="open-run" data-id="${esc(run.run_id)}">时间线</button>`,
    __rowClass: run.run_id === state.activeRunId ? 'selected' : '',
  }));
  area.innerHTML = tableHtml([
    { key: 'run', label: 'Run' },
    { key: 'task', label: 'Task' },
    { key: 'condition', label: '条件' },
    { key: 'attempt', label: '#' },
    { key: 'success', label: '成功' },
    { key: 'test', label: '测试' },
    { key: 'tokens', label: '输入/输出/总 Token', cls: 'num' },
    { key: 'tools', label: '工具', cls: 'num' },
    { key: 'steps', label: '步数', cls: 'num' },
    { key: 'duration', label: '耗时(ms)', cls: 'num' },
    { key: 'trace', label: 'Trace' },
    { key: 'debug', label: 'Debug' },
    { key: 'open', label: '' },
  ], rows);
}

async function openRunTrace(runId) {
  if (!state.activeExperimentId) { state.activeExperimentId = null; }
  state.activeRunId = runId;
  const [detail, trace] = await withBusy('正在加载 Run 轨迹', Promise.all([
    api(`/api/console/experiments/${encodeURIComponent(currentExperimentForRun(runId))}/runs/${encodeURIComponent(runId)}`),
    api(`/api/console/experiments/${encodeURIComponent(currentExperimentForRun(runId))}/runs/${encodeURIComponent(runId)}/trace`),
  ]));
  state.runDetail = detail;
  state.activeRunTrace = trace;
  renderRunList();
  renderRunTimeline();
}

function currentExperimentForRun() {
  return state.activeExperimentId;
}

function timelineHtml(trace, run) {
  const events = trace.events || [];
  const header = kvHtml([
    ['Run', `<span class="mono">${esc(trace.run_id)}</span>`],
    ['Task / 条件', `${esc(trace.task_id)} · ${conditionBadge(trace.condition)}`],
    ['成功 / 测试', `${successBadge(run)} ${esc(run.test_result || '')}`],
    ['Token（输入/输出/总）', `${fmtNumber(run.input_tokens, 0)} / ${fmtNumber(run.output_tokens, 0)} / ${fmtNumber(run.total_tokens, 0)}`],
    ['工具调用 / 步数', `${fmtNumber(run.tool_calls, 0)} / ${fmtNumber(run.steps, 0)}`],
    ['耗时', `${fmtNumber(run.duration_ms, 1)} ms`],
    ['修改文件', esc((run.changed_files || []).join(', ') || '—')],
    ['失败原因', esc(run.failure_reason || '—')],
    ['Debug', run.debug_config && run.debug_config.enabled ? 'ON（记录完整 Trace）' : 'OFF（未保存详细 Trace）'],
    ['Git Commit', `<span class="mono tiny">${esc(run.git_commit || '未钉住')}</span>`],
    ['prompt_hash', `<span class="mono tiny">${esc(String(run.prompt_hash || '').slice(0, 20))}…</span>`],
  ]);
  if (!events.length) {
    return header + noticeHtml('warn', '该 Run 没有 Trace 事件：可能是 Debug 模式为 OFF。');
  }
  const items = events.map((event) => {
    const cls = EVENT_TYPE_CLASSES[event.event_type] || 'muted';
    const duration = event.duration_ms === null || event.duration_ms === undefined
      ? '' : `<span class="tiny muted">${fmtNumber(event.duration_ms, 1)} ms</span>`;
    return `
      <li class="timeline-item">
        <span class="timeline-seq mono">#${fmtNumber(event.sequence, 0)}</span>
        <span class="badge ${cls}">${esc(EVENT_TYPE_LABELS[event.event_type] || event.event_type)}</span>
        <span class="tiny muted mono">${esc(event.source)}</span>
        <span class="tiny muted">${esc(formatTime(event.timestamp))}</span>
        ${duration}
        <details class="raw"><summary>payload</summary><div class="raw-body">
          <pre class="json">${esc(JSON.stringify(event.payload, null, 2))}</pre>
        </div></details>
      </li>`;
  }).join('');
  return `${header}<ul class="timeline">${items}</ul>`;
}

function renderRunTimeline() {
  const area = $('#runTimelineArea');
  if (!area) return;
  const trace = state.activeRunTrace;
  if (!trace) { area.innerHTML = emptyHtml('尚未选择 Run', '在上方列表中选择一个 Run。'); return; }
  area.innerHTML = timelineHtml(trace, state.runDetail || {});
}

/** 同一 Task 的 Baseline / Workspace 轨迹并排对照（验收：点击 Task 查看轨迹对照）。 */
async function compareTaskTraces(taskId) {
  if (!state.activeExperimentId) { showGlobalError('请先选择实验。'); return; }
  const area = $('#taskTraceCompareArea');
  if (!area) return;
  const detail = state.taskDetail && state.taskDetail.task
    && state.taskDetail.task.task_id === taskId
    ? state.taskDetail
    : await withBusy('正在加载 Task', () =>
      api(experimentSubPath(state.activeExperimentId, `tasks/${encodeURIComponent(taskId)}`)));
  const runs = detail.runs || [];
  const baseline = runs.find((run) => run.condition === 'baseline');
  const workspace = runs.find((run) => run.condition === 'workspace');
  if (!baseline || !workspace) {
    area.innerHTML = noticeHtml('warn', '该 Task 需要 Baseline 与 Workspace 各至少一次运行才能对照轨迹。');
    return;
  }
  area.innerHTML = loadingHtml('正在加载两条轨迹');
  const experimentId = state.activeExperimentId;
  const [baselineTrace, workspaceTrace] = await Promise.all([
    api(`/api/console/experiments/${encodeURIComponent(experimentId)}/runs/${encodeURIComponent(baseline.run_id)}/trace`),
    api(`/api/console/experiments/${encodeURIComponent(experimentId)}/runs/${encodeURIComponent(workspace.run_id)}/trace`),
  ]);
  const summary = (run, trace) => `
    <div class="trace-compare-head">
      ${conditionBadge(run.condition)}
      <span class="tiny muted">Run <span class="mono">${esc(run.run_id)}</span> ·
        Token ${fmtNumber(run.total_tokens, 0)} ·
        工具 ${fmtNumber(run.tool_calls, 0)} ·
        步数 ${fmtNumber(run.steps, 0)} ·
        耗时 ${fmtNumber(run.duration_ms, 1)} ms ·
        Trace ${fmtNumber(trace.event_count, 0)} 条</span>
    </div>`;
  area.innerHTML = `
    <div class="notice info">同一 Task、同一 Prompt（<span class="mono">${esc(String(baseline.prompt_hash || '').slice(0, 16))}…</span>），只改变 Workspace 是否可用。</div>
    <div class="trace-compare">
      <div class="trace-compare-col">
        ${summary(baseline, baselineTrace)}
        ${timelineHtml(baselineTrace, baseline)}
      </div>
      <div class="trace-compare-col">
        ${summary(workspace, workspaceTrace)}
        ${timelineHtml(workspaceTrace, workspace)}
      </div>
    </div>`;
}

/* ---------- 第二层：机制分析 ---------- */
function renderMechanism() {
  const area = $('#mechanismArea');
  if (!area) return;
  const analysis = latestAnalysis();
  if (!analysis || !analysis.layer2 || !analysis.layer2.chain || !analysis.layer2.chain.length) {
    area.innerHTML = emptyHtml('尚无机制分析', '先运行一次 BOTH 对照实验。');
    return;
  }
  const layer2 = analysis.layer2;
  const chain = layer2.chain.map((stage) => `
    <li class="chain-item">
      <span class="chain-stage">${esc(MECHANISM_LABELS[stage.stage] || stage.stage)}</span>
      <span class="mono">${fmtNumber(stage.baseline)}</span>
      <span class="arrow">→</span>
      <span class="mono">${fmtNumber(stage.workspace)}</span>
      <span class="badge ${stage.delta < 0 ? 'ok' : (stage.delta > 0 ? 'warn' : 'muted')}">Δ ${esc(fmtSigned(stage.delta, 2))}（${esc(fmtRelative(stage.relative_change))}）</span>
    </li>`).join('');
  const deltas = layer2.deltas || {};
  const rows = Object.keys(deltas).map((key) => ({
    metric: esc(MECHANISM_LABELS[key] || key),
    baseline: fmtNumber(deltas[key].baseline),
    workspace: fmtNumber(deltas[key].workspace),
    delta: esc(fmtSigned(deltas[key].delta, 2)),
    relative: esc(fmtRelative(deltas[key].relative_change)),
  }));
  const breakdown = (layer2.per_run || []).map((run) => ({
    run: `<span class="mono">${esc(run.run_id)}</span>`,
    condition: conditionBadge(run.condition),
    context: `${fmtNumber(run.context_requests, 0)} 次 / ${fmtNumber(run.context_tokens, 0)} tok / ${fmtNumber(run.workspace_objects_retrieved, 0)} 对象`,
    files: `${fmtNumber(run.files_read, 0)}（直接 ${fmtNumber(run.direct_file_reads, 0)} / Gateway ${fmtNumber(run.gateway_file_reads, 0)}）`,
    search: fmtNumber(run.search_calls, 0),
    repeated: fmtNumber(run.repeated_reads, 0),
    tools: fmtNumber(run.tool_calls, 0),
    errors: fmtNumber(run.errors, 0),
    recovery: fmtNumber(run.recovery_attempts, 0),
    tests: `${fmtNumber(run.tests, 0)} / 失败 ${fmtNumber(run.test_failures, 0)} / 重试 ${fmtNumber(run.test_retries, 0)}`,
  }));
  area.innerHTML = `
    <div class="notice info">${esc(layer2.note || '')}</div>
    <h4 style="margin:6px 0;">行为差异链（只报告差值，不主张因果）</h4>
    <ul class="chain">${chain}</ul>
    <h4 style="margin:14px 0 6px;">机制指标对照</h4>
    ${tableHtml([
      { key: 'metric', label: '行为量' },
      { key: 'baseline', label: 'Baseline 均值', cls: 'num' },
      { key: 'workspace', label: 'Workspace 均值', cls: 'num' },
      { key: 'delta', label: 'Δ', cls: 'num' },
      { key: 'relative', label: '相对变化', cls: 'num' },
    ], rows)}
    <h4 style="margin:14px 0 6px;">逐 Run 机制明细</h4>
    ${tableHtml([
      { key: 'run', label: 'Run' },
      { key: 'condition', label: '条件' },
      { key: 'context', label: 'Context 使用' },
      { key: 'files', label: '文件读取' },
      { key: 'search', label: '搜索', cls: 'num' },
      { key: 'repeated', label: '重复读取', cls: 'num' },
      { key: 'tools', label: '工具', cls: 'num' },
      { key: 'errors', label: '错误', cls: 'num' },
      { key: 'recovery', label: '恢复', cls: 'num' },
      { key: 'tests', label: '测试' },
    ], breakdown)}`;
}

/* ---------- 实验写操作 ---------- */
async function createExperiment(form) {
  const values = formValues(form);
  if (!values.name) { showGlobalError('实验名称不能为空。'); return; }
  if (!values.repository) { showGlobalError('目标仓库不能为空。'); return; }
  const body = {
    name: values.name,
    description: values.description || '',
    repository: values.repository,
    model: values.model || 'reference-replay-agent',
    repeat_count: Math.max(1, Number(values.repeat_count) || 1),
    seed: Number(values.seed) || 0,
  };
  if (values.git_commit) body.git_commit = values.git_commit;
  const created = await withBusy('正在创建实验', () =>
    api('/api/console/experiments', { method: 'POST', body }));
  form.reset();
  toast(`实验 ${created.experiment_id} 已创建。`);
  await loadExperiments({ silent: true });
  await setActiveExperiment(created.experiment_id, { silent: true });
  selectExperimentTab('run');
}

async function createTaskCard(form) {
  if (!state.activeExperimentId) { showGlobalError('请先选择当前实验。'); return; }
  const values = formValues(form);
  if (!values.title || !values.prompt) { showGlobalError('Task 标题与 Prompt 均为必填项。'); return; }
  const body = {
    title: values.title,
    prompt: values.prompt,
    acceptance_criteria: values.acceptance_criteria || '',
    category: values.category || 'general',
    difficulty: values.difficulty || 'medium',
  };
  if (values.reference_plan && values.reference_plan.trim()) {
    try {
      body.reference_plan = JSON.parse(values.reference_plan);
    } catch (error) {
      showGlobalError('参考 Agent 计划不是合法 JSON。');
      return;
    }
  }
  await withBusy('正在创建 Task Card', () =>
    api(experimentSubPath(state.activeExperimentId, 'tasks'), { method: 'POST', body }));
  form.reset();
  toast('Task Card 已创建。');
  await refreshActiveExperiment();
}

async function analyzeExperiment() {
  if (!state.activeExperimentId) { showGlobalError('请先选择实验。'); return; }
  const body = {
    resamples: Math.max(100, Number($('#analyzerResamples').value) || 10000),
    confidence: Math.min(0.99, Math.max(0.5, Number($('#analyzerConfidence').value) || 0.95)),
    statistic: $('#analyzerStatistic').value || 'mean',
  };
  const analysis = await withBusy('正在运行 Analyzer（Bootstrap 重采样）', () =>
    api(experimentSubPath(state.activeExperimentId, 'analyze'), { method: 'POST', body }));
  toast(`分析完成：${analysis.verdict_label || analysis.verdict}`);
  await refreshActiveExperiment();
}

async function exportExperiment() {
  if (!state.activeExperimentId) { showGlobalError('请先选择实验。'); return; }
  const data = await withBusy('正在导出实验数据', () =>
    api(experimentSubPath(state.activeExperimentId, 'export')));
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `experiment-${state.activeExperimentId}.json`;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
  toast('实验数据已导出（原始 Trace 未被修改）。');
}

async function deleteExperiment(experimentId) {
  const target = experimentId || state.activeExperimentId;
  if (!target) { showGlobalError('请先选择实验。'); return; }
  if (!window.confirm(`删除实验 ${target} 的全部实验数据（Task / Run / Trace / Analysis）？此操作不可撤销。`)) return;
  const result = await withBusy('正在删除实验数据', () =>
    api(experimentSubPath(target, 'delete'), { method: 'POST', body: {} }));
  toast(`实验数据已删除：Run ${result.deleted ? result.deleted.runs : 0} 个。`);
  if (state.activeExperimentId === target) {
    state.activeExperimentId = null;
    state.experimentDetail = null;
    state.activeRunTrace = null;
    state.experimentRuns = [];
    state.experimentTasks = null;
  }
  await loadExperiments({ silent: true });
  await refreshActiveExperiment();
}

/* ---------- 实验 UI 绑定 ---------- */
function selectExperimentTab(tab) {
  if (!EXPERIMENT_TABS.includes(tab)) tab = 'list';
  state.experimentTab = tab;
  $$('.tab[data-experiment-tab]').forEach((button) => {
    button.classList.toggle('active', button.dataset.experimentTab === tab);
  });
  $$('#page-experiments .tab-panel').forEach((panel) => {
    panel.classList.toggle('active', panel.id === `experiment-${tab}`);
  });
}

function ensureExperimentTabLoaded() {
  const tab = state.experimentTab;
  if (tab === 'overview' || tab === 'analysis') {
    if (state.experimentDetail && state.experimentDetail.experiment_id !== state.activeExperimentId) {
      refreshActiveExperiment().catch(handleError);
    }
  }
  if (tab === 'tasks' && !state.experimentTasks) loadTaskComparison().catch(handleError);
  if (tab === 'run-detail' && !state.experimentRuns.length) loadRuns().catch(handleError);
}

function bindExperimentUi() {
  $$('[data-experiment-tab]').forEach((button) => {
    button.addEventListener('click', () => {
      selectExperimentTab(button.dataset.experimentTab);
      ensureExperimentTabLoaded();
      history.replaceState(null, '', `#/experiments/${state.experimentTab}`);
      if (state.experimentTab === 'tasks') loadTaskComparison().catch(handleError);
      if (state.experimentTab === 'run-detail') loadRuns().catch(handleError);
    });
  });
  const form = $('#experimentForm');
  if (form) form.addEventListener('submit', (event) => {
    event.preventDefault();
    createExperiment(event.target).catch(handleError);
  });
  const taskForm = $('#taskCardForm');
  if (taskForm) taskForm.addEventListener('submit', (event) => {
    event.preventDefault();
    createTaskCard(event.target).catch(handleError);
  });
  const select = $('#activeExperimentSelect');
  if (select) select.addEventListener('change', (event) => {
    setActiveExperiment(event.target.value).catch(handleError);
  });
  document.addEventListener('click', (event) => {
    const trigger = event.target.closest('[data-action]');
    if (!trigger) return;
    const action = trigger.dataset.action;
    if (action === 'set-workspace-mode') { setWorkspaceMode(trigger.dataset.mode); return; }
    if (action === 'set-debug-mode') { setDebugMode(trigger.dataset.mode); return; }
    if (action === 'run-experiment') { runExperiment().catch(handleError); return; }
    if (action === 'analyze-experiment') { analyzeExperiment().catch(handleError); return; }
    if (action === 'export-experiment') { exportExperiment().catch(handleError); return; }
    if (action === 'delete-experiment') { deleteExperiment(trigger.dataset.id).catch(handleError); return; }
    if (action === 'select-experiment') { setActiveExperiment(trigger.dataset.id).catch(handleError); return; }
    if (action === 'reload-experiments') { loadExperiments().catch(handleError); return; }
    if (action === 'reload-reproducibility') { reloadReproducibility().catch(handleError); return; }
    if (action === 'open-task') { openTaskDetail(trigger.dataset.id).catch(handleError); return; }
    if (action === 'compare-task-traces') { compareTaskTraces(trigger.dataset.id).catch(handleError); return; }
    if (action === 'open-run') { openRunTrace(trigger.dataset.id).catch(handleError); return; }
  });
  setWorkspaceMode(state.runWorkspaceMode);
  setDebugMode(state.runDebugMode);
}

/* ---------- 初始化 ---------- */
async function init() {
  try {
    const stored = localStorage.getItem('workspaceConsole.activeProject');
    if (stored) state.activeProjectId = stored;
    const storedExperiment = localStorage.getItem('workspaceConsole.activeExperiment');
    if (storedExperiment) state.activeExperimentId = storedExperiment;
  } catch (error) { /* 忽略本地存储错误 */ }
  bindNavigation();
  bindForms();
  bindExperimentUi();
  bindDelegatedActions();
  const parsed = parseHash();
  const valid = ['projects', 'code', 'semantic', 'pgmi', 'uml', 'context', 'system', 'experiments'];
  await loadProjects().catch(handleError);
  navigate(valid.includes(parsed.page) ? parsed.page : 'projects', { sub: parsed.sub });
  // 首次访问自动打开使用指南；?noguide=1 用于截图/自动化跳过。
  const skipGuide = new URLSearchParams(window.location.search).has('noguide');
  if (!skipGuide && !guideSeen()) openGuide();
}

document.addEventListener('DOMContentLoaded', init);/* ---------- 项目 UML 图谱 ---------- */
const UML_KIND_STYLE = {
  problem: { fill: '#fee2e2', stroke: '#be123c', text: '#7f1d1d' },
  goal: { fill: '#ede9fe', stroke: '#6d28d9', text: '#4c1d95' },
  module: { fill: '#dbeafe', stroke: '#2563eb', text: '#1e3a8a' },
  implementation: { fill: '#dcfce7', stroke: '#15803d', text: '#14532d' },
  file: { fill: '#fef3c7', stroke: '#b45309', text: '#78350f' },
};

async function loadProjectUml() {
  if (!state.activeProjectId) {
    $('#umlProjectSummary').innerHTML = emptyHtml('尚未选择项目', '请先在「项目」页选择当前项目，再回来生成 UML。');
    $('#umlDiagramsArea').innerHTML = '';
    return;
  }
  const maxNodes = parseInt($('#umlMaxNodes').value, 10) || 18;
  $('#umlProjectSummary').innerHTML = loadingHtml('正在生成项目 UML 视图');
  $('#umlDiagramsArea').innerHTML = '';
  const data = await withBusy('正在生成项目 UML 视图', () => api(
    projectPath(state.activeProjectId, `/uml?max_nodes=${encodeURIComponent(maxNodes)}`)
  ));
  state.projectUml = data || null;
  renderProjectUml(state.projectUml);
}

function renderProjectUml(data) {
  if (!data) {
    $('#umlProjectSummary').innerHTML = emptyHtml('暂无 UML 数据', '请先选择项目并生成。');
    return;
  }
  const project = data.project || {};
  const summary = data.summary || {};
  const guide = (data.reading_guide || []).map((item) => `<li>${esc(item)}</li>`).join('');
  $('#umlProjectSummary').innerHTML = `
    <div class="grid cols-4">
      ${metricCard('项目 ID', project.project_id || '')}
      ${metricCard('文件节点', summary.file_count ?? 0)}
      ${metricCard('语义模块', summary.module_count ?? 0)}
      ${metricCard('视图数量', summary.diagram_count ?? 0)}
    </div>
    <div class="sem-body" style="margin-top:12px;">${esc(data.purpose || '')}</div>
    <div class="tiny muted mono break" style="margin-top:4px;">项目根路径：${esc(project.root_path || '')}</div>
    ${guide ? `<details style="margin-top:10px;"><summary class="small">数学读图说明</summary><ul class="small" style="margin:8px 0 0 18px;">${guide}</ul></details>` : ''}
  `;
  const diagrams = data.diagrams || [];
  if (!diagrams.length) {
    $('#umlDiagramsArea').innerHTML = emptyHtml('暂无视图', '当前项目还没有足够的事实生成 UML。');
    return;
  }
  $('#umlDiagramsArea').innerHTML = diagrams.map((diagram) => renderUmlDiagram(diagram)).join('');
}

function renderUmlDiagram(diagram) {
  const nodes = diagram.nodes || [];
  const edges = diagram.edges || [];
  const rows = nodes.map((node) => ({
    node: `<span class="mono">${esc(node.label || node.id)}</span><div class="tiny muted">${esc(node.id)}</div>`,
    kind: `<span class="badge info">${esc(node.kind_label || node.kind)}</span>`,
    purpose: esc(node.purpose || ''),
    paths: (node.paths || []).length
      ? (node.paths || []).map((path) => `<span class="mono tiny break">${esc(path)}</span>`).join('<br>')
      : '<span class="muted">无物理路径（语义节点）</span>',
    degree: esc(String(node.degree ?? 0)),
  }));
  const edgeRows = edges.map((edge) => ({
    source: esc(edge.source || ''),
    target: esc(edge.target || ''),
    relation: esc(edge.relation_label || edge.relation_type || ''),
    label: esc(edge.label || ''),
  }));
  return `<div class="card">
    <span class="badge info">${esc(diagram.uml_type || 'UML')}</span>
    <h3>${esc(diagram.title || '')}</h3>
    <p class="hint">${esc(diagram.purpose || '')}</p>
    <div class="notice info">${esc(diagram.math_hint || '')}</div>
    ${diagram.truncated ? `<div class="notice warn">${esc(diagram.note || '')}</div>` : ''}
    ${nodes.length ? renderUmlSvg(diagram) : emptyHtml('暂无节点', diagram.note || '没有足够数据。')}
    <div class="detail-section"><h3>节点说明：目的与路径 <span class="badge">${nodes.length}</span></h3>
      ${tableHtml([
        { key: 'node', label: '节点' }, { key: 'kind', label: '类型' },
        { key: 'purpose', label: '目的 / 含义' }, { key: 'paths', label: '真实路径' },
        { key: 'degree', label: '度数', cls: 'num' },
      ], rows)}
    </div>
    ${edges.length ? `<details style="margin-top:12px;"><summary class="small">查看关系边（${edges.length}）</summary>${tableHtml([
      { key: 'source', label: '起点 ID' }, { key: 'target', label: '终点 ID' },
      { key: 'relation', label: '关系' }, { key: 'label', label: '说明' },
    ], edgeRows)}</details>` : ''}
  </div>`;
}
function truncateText(value, length) {
  const text = String(value || '');
  return text.length <= length ? text : `${text.slice(0, Math.max(1, length - 1))}…`;
}

function renderUmlSvg(diagram) {
  const nodes = diagram.nodes || [];
  const edges = diagram.edges || [];
  const width = 1120;
  const height = 760;
  const positions = {};
  const levels = Array.from(new Set(nodes.map((node) => Number(node.level || 0)))).sort((a, b) => a - b);
  if (diagram.layout === 'layered') {
    const left = 100;
    const right = width - 100;
    const top = 72;
    const bottom = height - 72;
    levels.forEach((level, levelIndex) => {
      const group = nodes.filter((node) => Number(node.level || 0) === level);
      const x = levels.length === 1 ? width / 2 : left + ((right - left) * levelIndex) / (levels.length - 1);
      group.forEach((node, index) => {
        const y = group.length === 1 ? height / 2 : top + ((bottom - top) * index) / (group.length - 1);
        positions[node.id] = { x, y };
      });
    });
  } else {
    const cx = width / 2;
    const cy = height / 2;
    const rx = Math.min(width / 2 - 130, 440);
    const ry = Math.min(height / 2 - 95, 295);
    nodes.forEach((node, index) => {
      const angle = -Math.PI / 2 + (2 * Math.PI * index) / Math.max(1, nodes.length);
      positions[node.id] = { x: cx + Math.cos(angle) * rx, y: cy + Math.sin(angle) * ry };
    });
  }

  const markerId = `uml-arrow-${diagram.id || 'view'}`;
  const edgeSvg = edges.map((edge) => {
    const source = positions[edge.source];
    const target = positions[edge.target];
    if (!source || !target) return '';
    const midX = (source.x + target.x) / 2;
    const path = `M ${source.x.toFixed(1)} ${source.y.toFixed(1)} C ${midX.toFixed(1)} ${source.y.toFixed(1)}, ${midX.toFixed(1)} ${target.y.toFixed(1)}, ${target.x.toFixed(1)} ${target.y.toFixed(1)}`;
    const label = truncateText(edge.label || edge.relation_label || '', 18);
    const labelSvg = edges.length <= 14 && label
      ? `<text x="${((source.x + target.x) / 2).toFixed(1)}" y="${((source.y + target.y) / 2 - 7).toFixed(1)}" text-anchor="middle" font-size="11" fill="#475569" stroke="#ffffff" stroke-width="4" paint-order="stroke">${esc(label)}</text>`
      : '';
    return `<g><title>${esc(edge.relation_label || '')}：${esc(edge.label || '')}</title><path d="${path}" fill="none" stroke="#94a3b8" stroke-width="1.6" marker-end="url(#${markerId})" />${labelSvg}</g>`;
  }).join('');

  const nodeSvg = nodes.map((node) => {
    const pos = positions[node.id];
    if (!pos) return '';
    const style = UML_KIND_STYLE[node.kind] || UML_KIND_STYLE.file;
    const nodeWidth = 196;
    const nodeHeight = 70;
    const x = Math.max(10, Math.min(width - nodeWidth - 10, pos.x - nodeWidth / 2));
    const y = Math.max(10, Math.min(height - nodeHeight - 10, pos.y - nodeHeight / 2));
    const pathHint = (node.paths || []).length
      ? truncateText((node.paths || [])[0], 27)
      : '语义节点';
    const title = [node.purpose || '', ...(node.paths || [])].join('\n');
    return `<g data-action="open-uml-node" data-id="${esc(node.id)}" tabindex="0" style="cursor:pointer;">
      <title>${esc(title)}</title>
      <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${nodeWidth}" height="${nodeHeight}" rx="14" fill="${style.fill}" stroke="${style.stroke}" stroke-width="1.8" />
      <text x="${(x + 12).toFixed(1)}" y="${(y + 23).toFixed(1)}" font-size="13.5" font-weight="700" fill="${style.text}">${esc(truncateText(node.label || node.id, 25))}</text>
      <text x="${(x + 12).toFixed(1)}" y="${(y + 43).toFixed(1)}" font-size="11" fill="#475569">${esc(node.kind_label || node.kind)} · degree ${esc(String(node.degree ?? 0))}</text>
      <text x="${(x + 12).toFixed(1)}" y="${(y + 60).toFixed(1)}" font-size="10" fill="#64748b">${esc(pathHint)}</text>
    </g>`;
  }).join('');

  const diagramId = esc(diagram.id || 'view');
  return `<div class="uml-zoom-shell" data-uml-shell="${diagramId}">
    <div class="btn-row" style="align-items:center;margin-bottom:8px;">
      <button type="button" class="btn small ghost" data-action="uml-zoom-out" data-id="${diagramId}">− 缩小</button>
      <button type="button" class="btn small ghost" data-action="uml-zoom-in" data-id="${diagramId}">+ 放大</button>
      <button type="button" class="btn small ghost" data-action="uml-zoom-reset" data-id="${diagramId}">重置</button>
      <span class="badge muted" id="umlZoomLabel-${diagramId}">100%</span>
      <span class="tiny muted">滚轮缩放 · 拖拽平移 · 点击节点看详情</span>
    </div>
    <div class="uml-viewport" data-uml-viewport="${diagramId}" style="overflow:hidden;height:620px;position:relative;background:#fbfdff;border:1px solid var(--line);border-radius:12px;cursor:grab;touch-action:none;">
      <svg data-uml-svg="${diagramId}" data-base-width="${width}" data-base-height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(diagram.title || 'UML 图')}" style="width:100%;height:100%;display:block;">
        <defs><marker id="${markerId}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#94a3b8" /></marker></defs>
        <rect x="0" y="0" width="${width}" height="${height}" fill="#fbfdff" />
        ${edgeSvg}
        ${nodeSvg}
      </svg>
    </div>
  </div>`;
}
function findUmlNode(nodeId) {
  const diagrams = (state.projectUml && state.projectUml.diagrams) || [];
  for (const diagram of diagrams) {
    const node = (diagram.nodes || []).find((item) => item.id === nodeId);
    if (node) {
      const edges = (diagram.edges || []).filter((edge) => edge.source === nodeId || edge.target === nodeId);
      return { node, diagram, edges };
    }
  }
  return null;
}

function umlNeighborLabel(diagram, nodeId) {
  const node = (diagram.nodes || []).find((item) => item.id === nodeId);
  return node ? (node.label || node.id) : nodeId;
}

function renderUmlNodeRelations(diagram, edges) {
  if (!edges.length) return '<div class="muted small">该节点当前没有可见关系边。</div>';
  const rows = edges.map((edge) => {
    const outgoing = edge.source === state.currentUmlNode.node.id;
    const other = outgoing ? edge.target : edge.source;
    return {
      direction: outgoing ? '<span class="badge info">出边</span>' : '<span class="badge muted">入边</span>',
      relation: esc(edge.relation_label || edge.relation_type || ''),
      other: `<span class="mono">${esc(umlNeighborLabel(diagram, other))}</span>`,
      detail: esc(edge.label || ''),
    };
  });
  return tableHtml([
    { key: 'direction', label: '方向' },
    { key: 'relation', label: '关系' },
    { key: 'other', label: '另一端' },
    { key: 'detail', label: '说明' },
  ], rows);
}

function openUmlNode(nodeId) {
  const found = findUmlNode(nodeId);
  if (!found) return;
  state.currentUmlNode = { ...found, node: found.node };
  const node = found.node;
  const paths = (node.paths || []).length
    ? (node.paths || []).map((path) => `<div class="mono small break">${esc(path)}</div>`).join('')
    : '<span class="muted small">该节点是语义节点，没有直接物理路径。</span>';
  const semanticActions = [];
  const semanticNode = node.kind === 'problem'
    || (node.kind === 'goal' && /^G-/.test(String(node.id)))
    || (node.kind === 'module' && /^M-/.test(String(node.id)));
  if (semanticNode) {
    semanticActions.push(`<button type="button" class="btn small ghost" data-action="uml-open-semantic" data-type="${esc(node.kind)}" data-id="${esc(node.id)}">查看完整语义链</button>`);
  }
  if (node.kind === 'file') {
    semanticActions.push(`<button type="button" class="btn small ghost" data-action="uml-open-object" data-id="${esc(node.id)}">打开文件详情</button>`);
  }
  if (node.kind === 'module' && node.meta && node.meta.module_id) {
    semanticActions.push(`<button type="button" class="btn small ghost" data-action="uml-open-semantic" data-type="module" data-id="${esc(node.meta.module_id)}">查看模块语义</button>`);
  }
  if ((node.paths || []).length) {
    semanticActions.push('<button type="button" class="btn primary" data-action="uml-node-context">生成 Agent 上下文</button>');
  }
  if (node.kind === 'module' && /^M-/.test(String(node.id))) {
    semanticActions.push('<button type="button" class="btn primary" data-action="uml-start-task">开始受控模块任务</button>');
  }
  $('#umlNodeModalTitle').textContent = `${node.kind_label || '节点'}：${node.label || node.id}`;
  $('#umlNodeModalBody').innerHTML = `
    <div class="btn-row" style="margin-bottom:10px;">
      <span class="badge info">${esc(node.kind_label || node.kind)}</span>
      <span class="badge muted">degree ${esc(String(node.degree ?? 0))}</span>
    </div>
    <div class="detail-section"><h3>目的 / 含义</h3><div class="sem-body">${esc(node.purpose || '尚未填写说明')}</div></div>
    <div class="detail-section"><h3>真实路径</h3>${paths}</div>
    <div class="detail-section"><h3>关系边</h3>${renderUmlNodeRelations(found.diagram, found.edges)}</div>
    <div id="umlNodeContextArea"></div>
    <div class="btn-row" style="margin-top:14px;">${semanticActions.join('')}</div>
  `;
  openModal('umlNodeModal');
}
async function generateUmlNodeContext() {
  if (!state.currentUmlNode || !state.activeProjectId) return;
  const { node } = state.currentUmlNode;
  const area = $('#umlNodeContextArea');
  if (!area) return;
  const paths = node.paths || [];
  const pathText = paths.slice(0, 12).map((path) => `- ${path}`).join('\n');
  const task = [
    `请围绕「${node.label || node.id}」完成一个受控的小范围修改。`,
    `节点类型：${node.kind_label || node.kind}`,
    `目的：${node.purpose || '根据项目事实判断'}`,
    paths.length ? `优先关注路径：\n${pathText}` : '',
    paths.length > 12 ? `（还有 ${paths.length - 12} 个文件路径，未全部列出）` : '',
    '要求：先说明影响范围；不要越过模块边界；修改后报告改动文件、关系和测试结果。',
  ].filter(Boolean).join('\n');
  area.innerHTML = loadingHtml('正在用 ContextEngine 生成受控上下文');
  try {
    const data = await withBusy('正在生成 Agent 上下文', () => api(
      projectPath(state.activeProjectId, '/context'),
      { method: 'POST', body: { task, max_items: 8 } }
    ));
    state.currentUmlContext = data || null;
    const items = (data && data.items) || [];
    const rows = items.map((item) => ({
      item: `<span class="mono">${esc(item.id || '')}</span><div class="tiny muted">${esc(item.kind || '')}</div>`,
      path: item.path ? `<span class="mono tiny break">${esc(item.path)}</span>` : '<span class="muted">语义条目</span>',
      score: esc(String(item.score ?? '')),
      reason: esc(item.reason || ''),
      tokens: esc(String(item.full_tokens ?? '')),
    }));
    area.innerHTML = `
      <div class="detail-section">
        <h3>Agent ContextPackage <span class="badge ok">总 Token ${esc(String((data && data.total_tokens) || 0))}</span></h3>
        <div class="notice info">任务书已包含节点目的、真实路径与边界要求。下面是 Gateway/ContextEngine 实际选出的最小上下文。</div>
        ${rows.length ? tableHtml([
          { key: 'item', label: '对象' }, { key: 'path', label: '路径' },
          { key: 'score', label: '得分' }, { key: 'reason', label: '选取原因' },
          { key: 'tokens', label: '全文 Token', cls: 'num' },
        ], rows) : emptyHtml('未选中上下文', '当前节点没有匹配到可读取的文件或语义条目。')}
        <div class="btn-row" style="margin-top:10px;">
          <button type="button" class="btn small ghost" data-action="toggle-raw" data-target="umlContextRaw">展开 / 收起 JSON</button>
          <button type="button" class="btn small" data-action="copy-raw" data-target="umlContextRaw">复制上下文 JSON</button>
        </div>
        <pre id="umlContextRaw" class="mono small" hidden style="white-space:pre-wrap;max-height:320px;overflow:auto;">${esc(JSON.stringify(data, null, 2))}</pre>
      </div>`;
  } catch (error) {
    area.innerHTML = noticeHtml('error', error.message || '生成 Agent 上下文失败。');
  }
}
let umlDragState = null;
let umlSuppressClick = false;

function umlViewBox(svg) {
  const parts = (svg.getAttribute('viewBox') || '0 0 1120 760').split(/\s+/).map(Number);
  return { x: parts[0], y: parts[1], w: parts[2], h: parts[3] };
}

function setUmlViewBox(svg, box) {
  svg.setAttribute('viewBox', `${box.x} ${box.y} ${box.w} ${box.h}`);
  const baseWidth = Number(svg.dataset.baseWidth || 1120);
  const label = document.getElementById(`umlZoomLabel-${svg.dataset.umlSvg}`);
  if (label) label.textContent = `${Math.round((baseWidth / box.w) * 100)}%`;
}

function zoomUml(diagramId, factor, clientX, clientY) {
  const svg = document.querySelector(`svg[data-uml-svg="${diagramId}"]`);
  if (!svg) return;
  const box = umlViewBox(svg);
  const baseWidth = Number(svg.dataset.baseWidth || 1120);
  const baseHeight = Number(svg.dataset.baseHeight || 760);
  const newW = Math.max(baseWidth / 6, Math.min(baseWidth * 1.15, box.w / factor));
  const newH = newW * (baseHeight / baseWidth);
  let localX = box.x + box.w / 2;
  let localY = box.y + box.h / 2;
  if (clientX !== undefined && clientY !== undefined) {
    const point = svg.createSVGPoint();
    point.x = clientX;
    point.y = clientY;
    const matrix = svg.getScreenCTM();
    if (matrix) {
      const local = point.matrixTransform(matrix.inverse());
      localX = local.x;
      localY = local.y;
    }
  }
  const next = {
    x: localX - (localX - box.x) * (newW / box.w),
    y: localY - (localY - box.y) * (newH / box.h),
    w: newW,
    h: newH,
  };
  setUmlViewBox(svg, next);
}

function resetUmlZoom(diagramId) {
  const svg = document.querySelector(`svg[data-uml-svg="${diagramId}"]`);
  if (!svg) return;
  setUmlViewBox(svg, {
    x: 0,
    y: 0,
    w: Number(svg.dataset.baseWidth || 1120),
    h: Number(svg.dataset.baseHeight || 760),
  });
}

function handleUmlPointerDown(event) {
  const viewport = event.target.closest && event.target.closest('.uml-viewport');
  if (!viewport || event.button !== 0) return;
  const svg = viewport.querySelector('svg[data-uml-svg]');
  if (!svg) return;
  umlDragState = {
    viewport,
    svg,
    startX: event.clientX,
    startY: event.clientY,
    box: umlViewBox(svg),
    moved: false,
  };
  viewport.style.cursor = 'grabbing';
}

function handleUmlPointerMove(event) {
  if (!umlDragState) return;
  const dx = event.clientX - umlDragState.startX;
  const dy = event.clientY - umlDragState.startY;
  if (Math.abs(dx) + Math.abs(dy) > 3) umlDragState.moved = true;
  const rect = umlDragState.svg.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const scaleX = umlDragState.box.w / rect.width;
  const scaleY = umlDragState.box.h / rect.height;
  setUmlViewBox(umlDragState.svg, {
    x: umlDragState.box.x - dx * scaleX,
    y: umlDragState.box.y - dy * scaleY,
    w: umlDragState.box.w,
    h: umlDragState.box.h,
  });
  event.preventDefault();
}

function handleUmlPointerUp() {
  if (!umlDragState) return;
  if (umlDragState.moved) umlSuppressClick = true;
  umlDragState.viewport.style.cursor = 'grab';
  umlDragState = null;
}

function handleUmlWheel(event) {
  const viewport = event.target.closest && event.target.closest('.uml-viewport');
  if (!viewport) return;
  const svg = viewport.querySelector('svg[data-uml-svg]');
  if (!svg) return;
  event.preventDefault();
  zoomUml(svg.dataset.umlSvg, event.deltaY < 0 ? 1.12 : 1 / 1.12, event.clientX, event.clientY);
}
async function startUmlModuleTask() {
  if (!state.currentUmlNode || !state.activeProjectId) return;
  const node = state.currentUmlNode.node;
  const area = $('#umlNodeContextArea');
  area.innerHTML = loadingHtml('正在创建受控模块任务');
  const taskText = [
    `围绕模块「${node.label || node.id}」完成一个受控的小范围修改。`,
    `模块目的：${node.purpose || ''}`,
    `真实路径：${(node.paths || []).slice(0, 12).join('、')}`,
    '要求：先说明影响范围；不要越过模块边界；修改后报告改动文件与测试结果。',
  ].join('\n');
  try {
    const data = await withBusy('正在创建模块任务', () => api(
      projectPath(state.activeProjectId, `/modules/${encodeURIComponent(node.id)}/tasks`),
      { method: 'POST', body: { actor: 'ModuleWorkflowAgent', task_text: taskText, max_items: 8 } }
    ));
    state.currentUmlTask = data.task;
    renderUmlTaskPanel(data.task);
  } catch (error) {
    area.innerHTML = noticeHtml('error', error.message || '创建模块任务失败。');
  }
}

function renderUmlTaskPanel(task) {
  const area = $('#umlNodeContextArea');
  const items = (task.context && task.context.items) || [];
  const rows = items.map((item) => ({
    path: item.path ? `<span class="mono tiny break">${esc(item.path)}</span>` : '<span class="muted">语义条目</span>',
    score: esc(String(item.score ?? '')),
    reason: esc(item.reason || ''),
    tokens: esc(String(item.full_tokens ?? '')),
  }));
  area.innerHTML = `<div class="detail-section">
    <h3>受控模块任务 <span class="badge warn">${esc(task.status || 'open')}</span></h3>
    <div class="small">任务 ID：<span class="mono">${esc(task.task_id || '')}</span></div>
    <div class="notice info">任务已由模块实现文件播种生成上下文。Agent 修改文件并记录变化后，可点击「完成并检查漂移」。</div>
    ${rows.length ? tableHtml([
      { key: 'path', label: '路径' }, { key: 'score', label: '得分' },
      { key: 'reason', label: '原因' }, { key: 'tokens', label: '全文 Token', cls: 'num' },
    ], rows) : emptyHtml('暂无上下文', '模块没有可用实现文件。')}
    <div class="btn-row" style="margin-top:10px;">
      <button type="button" class="btn primary" data-action="uml-complete-task">完成并检查漂移</button>
      <button type="button" class="btn small ghost" data-action="toggle-raw" data-target="umlTaskRaw">展开 / 收起任务 JSON</button>
      <button type="button" class="btn small" data-action="copy-raw" data-target="umlTaskRaw">复制任务 JSON</button>
    </div>
    <pre id="umlTaskRaw" class="mono small" hidden style="white-space:pre-wrap;max-height:320px;overflow:auto;">${esc(JSON.stringify(task, null, 2))}</pre>
    <div id="umlCheckpointArea"></div>
  </div>`;
}

async function completeUmlModuleTask() {
  if (!state.currentUmlTask) return;
  const area = $('#umlCheckpointArea');
  area.innerHTML = loadingHtml('正在检查代码变化与语义漂移');
  try {
    const data = await withBusy('正在生成 Checkpoint', () => api(
      `/api/console/module-tasks/${encodeURIComponent(state.currentUmlTask.task_id)}/complete`,
      { method: 'POST', body: { actor: 'ModuleWorkflowAgent', evidence_summary: 'UML 前端模块任务完成检查' } }
    ));
    const checkpoint = data.checkpoint;
    state.currentUmlCheckpoint = checkpoint;
    const changed = (checkpoint.changed_files || []).map((item) => `<div class="mono small break">${esc(item.path)}（${esc(String(item.before_hash || '').slice(0, 8))} → ${esc(String(item.after_hash || '').slice(0, 8))}）</div>`).join('');
    area.innerHTML = `<div class="detail-section">
      <h3>Checkpoint <span class="badge ${checkpoint.drift_detected ? 'danger' : 'ok'}">${esc(checkpoint.status || '')}</span></h3>
      <div class="small">${checkpoint.drift_detected ? '检测到 Semantic Drift：代码发生变化，但模块语义没有同步，需要人工确认。' : '未检测到语义漂移。'}</div>
      ${changed ? `<div style="margin-top:8px;">${changed}</div>` : ''}
      ${checkpoint.drift_detected ? `<div class="btn-row" style="margin-top:10px;">
        <button type="button" class="btn primary" data-action="uml-checkpoint-accept" data-id="${esc(String(checkpoint.checkpoint_id))}">确认通过</button>
        <button type="button" class="btn danger" data-action="uml-checkpoint-reject" data-id="${esc(String(checkpoint.checkpoint_id))}">打回</button>
      </div>` : ''}
    </div>`;
  } catch (error) {
    area.innerHTML = noticeHtml('error', error.message || '完成模块任务失败。');
  }
}

async function decideUmlCheckpoint(checkpointId, decision) {
  const area = $('#umlCheckpointArea');
  area.innerHTML = loadingHtml('正在记录人工确认');
  try {
    const data = await withBusy('正在记录 Checkpoint 决策', () => api(
      `/api/console/module-checkpoints/${encodeURIComponent(checkpointId)}/decision`,
      { method: 'POST', body: { actor: 'HumanReviewer', decision, reason: `UML 前端人工${decision === 'accepted' ? '确认' : '打回'}` } }
    ));
    const checkpoint = data.checkpoint;
    area.innerHTML = `<div class="notice ${decision === 'accepted' ? 'ok' : 'warn'}">Checkpoint ${esc(String(checkpoint.checkpoint_id))} 已${decision === 'accepted' ? '确认通过' : '打回'}。</div>`;
  } catch (error) {
    area.innerHTML = noticeHtml('error', error.message || '记录 Checkpoint 决策失败。');
  }
}
