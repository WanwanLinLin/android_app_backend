<template>
  <div class="jev-page fade-up">
    <!-- 顶部：标题 + 服务状态 -->
    <div class="jev-header">
      <div class="jev-hello">
        <h1>JEV决策模型<span class="beta">Beta</span></h1>
        <p>单步决策打分：给定问题与候选项，返回候选项上的概率分布与 argmax 选择（仅文本，协议 {{ protocol }}）</p>
      </div>
      <div class="jev-header-actions">
        <el-tag :type="online ? 'success' : 'danger'" effect="light" round size="large" class="status-tag">
          <span class="dot" :class="online ? 'dot-on' : 'dot-off'"></span>
          {{ online ? '服务在线' : '服务不可达' }}
        </el-tag>
        <el-button :icon="Refresh" circle plain title="重新检测" @click="loadInfo" :loading="infoLoading" />
      </div>
    </div>

    <!-- 服务信息 -->
    <el-row :gutter="16" class="info-row">
      <el-col :xs="24" :md="14">
        <el-card shadow="never" class="info-card">
          <template #header>
            <div class="card-head">
              <el-icon><Cpu /></el-icon><span>模型与能力</span>
            </div>
          </template>
          <el-descriptions :column="2" size="small" border v-if="online">
            <el-descriptions-item label="权重">{{ srv.model || srv.model_conf || '—' }}</el-descriptions-item>
            <el-descriptions-item label="协议">{{ srv.protocol || '—' }}</el-descriptions-item>
            <el-descriptions-item label="候选项上限">{{ srv.max_options ?? '—' }}</el-descriptions-item>
            <el-descriptions-item label="校准槽位">{{ srv.native_choice_options ?? '—' }} 条</el-descriptions-item>
            <el-descriptions-item label="分组策略" :span="2">
              <el-tag v-for="s in (srv.strategies || [])" :key="s" size="small" effect="plain" round
                      style="margin-right:6px">{{ s }}</el-tag>
            </el-descriptions-item>
          </el-descriptions>
          <div v-else class="offline-tip">
            <el-icon><WarningFilled /></el-icon>
            <div>
              <div>读不到 JEV 决策服务的能力信息</div>
              <div class="muted mono" style="margin-top:4px">{{ lastError || info.error || '尚未检测' }}</div>
            </div>
          </div>
        </el-card>
      </el-col>

      <el-col :xs="24" :md="10">
        <el-card shadow="never" class="info-card">
          <template #header>
            <div class="card-head">
              <el-icon><Connection /></el-icon><span>连通性</span>
            </div>
          </template>
          <el-descriptions :column="1" size="small" border>
            <el-descriptions-item label="接入方式">
              <span class="muted">后台代理直连（服务地址不下发前端）</span>
            </el-descriptions-item>
            <el-descriptions-item label="探测耗时">
              {{ info.latency_ms != null ? info.latency_ms + ' ms' : '—' }}
            </el-descriptions-item>
            <el-descriptions-item label="/health">
              <el-tag v-if="info.health" size="small" type="success" effect="plain" round>{{ info.health.status }}</el-tag>
              <span v-else class="muted">—</span>
              <el-tooltip content="/health 是静态应答、不探测后端，后端挂了照样 200，不能当模型就绪信号" placement="top">
                <el-icon class="tip-ic"><QuestionFilled /></el-icon>
              </el-tooltip>
            </el-descriptions-item>
          </el-descriptions>
          <div class="notice">
            <div class="notice-title">使用前须知</div>
            <ul>
              <li>只有 <b>choice / choice_index</b> 可靠；概率常饱和成 1.0/0.0，别拿第二三名做二次决策</li>
              <li><b>thinking=auto 基本不触发</b>（置信度饱和后永不低于阈值），要思考就显式选 on（约慢 5 倍）</li>
              <li>候选项 <b>≤ {{ srv.native_choice_options || 16 }} 条</b>才是校准过的读数（adaptation=native），超出请换分组策略</li>
            </ul>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 决策测试台 -->
    <div class="bench">
      <el-card shadow="never" class="bench-card">
        <template #header>
          <div class="card-head">
            <el-icon><Aim /></el-icon><span>决策测试</span>
            <el-select v-model="sample" placeholder="载入样例" size="small" clearable
                       style="width:150px;margin-left:auto" @change="applySample">
              <el-option v-for="(s, k) in SAMPLES" :key="k" :value="k" :label="s.label" />
            </el-select>
          </div>
        </template>

        <el-form label-width="96px" class="bench-form">
          <el-form-item label="问题" required>
            <el-input v-model="form.question" type="textarea" :rows="2"
                      placeholder="要模型在若干候选项里选一个，如：What is the capital of France?" />
          </el-form-item>
          <el-form-item label="上下文">
            <el-input v-model="form.state" type="textarea" :rows="2"
                      placeholder="已知事实或背景，纯文本（可留空）" />
          </el-form-item>
          <el-form-item label="候选项" required>
            <div class="opts">
              <div v-for="(o, i) in form.options" :key="i" class="opt-row">
                <span class="opt-idx mono">{{ i }}</span>
                <el-input v-model="form.options[i]" size="small" :placeholder="`候选项 ${i + 1}`" />
                <el-button :icon="Delete" size="small" text :disabled="form.options.length <= 2"
                           @click="removeOption(i)" />
              </div>
              <div class="opt-foot">
                <el-button size="small" text type="primary" :icon="Plus"
                           :disabled="form.options.length >= maxOptions" @click="addOption">
                  添加候选项
                </el-button>
                <el-button size="small" text @click="clearOptions">清空</el-button>
                <span class="muted" style="margin-left:auto;font-size:12px">
                  已填 {{ filledOptions.length }} 条
                  <template v-if="filledOptions.length > nativeSlot">
                    （超出 {{ nativeSlot }} 条校准槽位，读数未校准）
                  </template>
                </span>
              </div>
            </div>
          </el-form-item>

          <el-collapse v-model="advanced" class="adv">
            <el-collapse-item title="高级选项（思考模式 / 分组策略 / 诊断）" name="adv">
              <el-form-item label="思考模式">
                <el-radio-group v-model="form.thinking">
                  <el-radio-button value="default">默认(=off)</el-radio-button>
                  <el-radio-button value="off">off</el-radio-button>
                  <el-radio-button value="auto">auto</el-radio-button>
                  <el-radio-button value="on">on</el-radio-button>
                </el-radio-group>
              </el-form-item>
              <template v-if="form.thinking === 'on'">
                <el-form-item label="思考预算">
                  <el-input-number v-model="form.think_budget" :min="64" :max="16384" :step="256" />
                  <span class="muted inline-tip">生成 token 上限（默认 2048）</span>
                </el-form-item>
                <el-form-item label="返回思考原文">
                  <el-switch v-model="form.return_reasoning" />
                </el-form-item>
              </template>
              <template v-if="form.thinking === 'auto'">
                <el-form-item label="触发阈值">
                  <el-input-number v-model="form.threshold" :min="0" :max="1" :step="0.05" :precision="2" />
                  <span class="muted inline-tip">max(prob) 低于该值才走 System 2</span>
                </el-form-item>
              </template>
              <el-form-item label="分组策略">
                <el-select v-model="form.strategy" style="width:200px" clearable
                           placeholder="不传=single">
                  <el-option v-for="s in (srv.strategies || ['single', 'tournament', 'permute'])"
                             :key="s" :value="s" :label="s" />
                </el-select>
                <span class="muted inline-tip">仅候选项超出校准槽位时生效</span>
              </el-form-item>
              <el-form-item label="读头诊断">
                <el-switch v-model="form.debug" />
                <span class="muted inline-tip">debug=true：返回没读到的候选项 token，用于排查分布不完整</span>
              </el-form-item>
            </el-collapse-item>
          </el-collapse>

          <div class="bench-actions">
            <el-button type="primary" round :loading="running" :icon="Promotion" @click="runDecide">
              运行决策
            </el-button>
            <span class="muted" v-if="result">
              服务端 {{ result.elapsed_seconds }}s · 逻辑请求 {{ result.num_model_requests }} 次
              · 网关 {{ result.proxy_elapsed_ms }} ms
            </span>
          </div>
        </el-form>
      </el-card>

      <el-card shadow="never" class="bench-card result-card">
        <template #header>
          <div class="card-head">
            <el-icon><PieChart /></el-icon><span>决策结果</span>
            <template v-if="result">
              <el-tag :type="result.adaptation === 'native' ? 'success' : 'warning'" effect="light" round
                      size="small" style="margin-left:auto">adaptation: {{ result.adaptation }}</el-tag>
            </template>
          </div>
        </template>

        <div v-if="!result && !running" class="result-empty">
          <el-icon :size="30"><DataAnalysis /></el-icon>
          <span>左侧填好问题与候选项后点「运行决策」</span>
        </div>
        <div v-else-if="running" class="result-empty">
          <el-icon class="is-loading" :size="26"><Loading /></el-icon>
          <span>模型推理中…</span>
        </div>

        <template v-else>
          <div class="choice-box">
            <div class="choice-label">模型选择</div>
            <div class="choice-value" :title="result.choice">{{ result.choice }}</div>
            <div class="choice-meta">
              <el-tag size="small" effect="plain" round class="mono">下标 {{ result.choice_index }}</el-tag>
              <el-tag size="small" effect="plain" round>置信度 {{ pct(confidence) }}</el-tag>
            </div>
          </div>

          <div v-if="missing.length" class="warn-box">
            <el-icon><WarningFilled /></el-icon>
            <span>读头缺失 {{ missing.length }} 个候选项 token（按概率 0 参与归一化），这份分布不完整。</span>
          </div>
          <div v-else-if="result.adaptation !== 'native'" class="warn-box">
            <el-icon><WarningFilled /></el-icon>
            <span>adaptation={{ result.adaptation }}：已跨出校准槽位，argmax 会随策略变化。</span>
          </div>

          <div class="prob-title">概率分布（和为 1）</div>
          <div class="prob-list">
            <div v-for="(p, i) in result.probabilities" :key="i" class="prob-row"
                 :class="{ picked: i === result.choice_index }">
              <span class="prob-idx mono">{{ i }}</span>
              <span class="prob-name" :title="result.options[i]">{{ result.options[i] }}</span>
              <div class="prob-bar"><i :style="{ width: barWidth(p) }"></i></div>
              <span class="prob-val mono">{{ p.toFixed(3) }}</span>
            </div>
          </div>

          <template v-if="result.thinking">
            <div class="prob-title">思考过程</div>
            <div class="think-box">
              <div class="muted" style="font-size:12px">
                mode={{ result.thinking.mode }} · threshold={{ result.thinking.threshold }}
                · budget={{ result.thinking.budget ?? '默认' }} · used={{ result.thinking.used }}
                <template v-if="result.thinking.used">
                  · tokens={{ result.thinking.think_tokens }}
                  · 预算内完成={{ result.thinking.finished_within_budget }}
                </template>
              </div>
              <pre v-if="result.thinking.reasoning" class="reasoning">{{ result.thinking.reasoning }}</pre>
              <div v-else class="muted" style="font-size:12px;margin-top:4px">
                未返回原文（打开「返回思考原文」开关后可见）
              </div>
            </div>
          </template>

          <el-collapse class="adv">
            <el-collapse-item title="原始响应 JSON" name="raw">
              <pre class="raw mono">{{ JSON.stringify(result, null, 2) }}</pre>
            </el-collapse-item>
          </el-collapse>
        </template>
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import {
  Refresh, Cpu, Connection, Aim, Plus, Delete, Promotion, PieChart,
  DataAnalysis, Loading, WarningFilled, QuestionFilled
} from '@element-plus/icons-vue'
import { jevInfo, jevDecide } from '@/api'

const info = ref({})
const srv = computed(() => ({ ...(info.value.info || {}), model_conf: info.value.model_conf }))
const online = computed(() => !!info.value.reachable)
const protocol = computed(() => srv.value.protocol || 'jev27-bare-v1')
const maxOptions = computed(() => srv.value.max_options || 238)
const nativeSlot = computed(() => srv.value.native_choice_options || 16)

const infoLoading = ref(false)
const lastError = ref('')
const running = ref(false)
const result = ref(null)
const advanced = ref([])
const sample = ref('')

const form = reactive({
  question: '', state: '', options: ['', '', '', ''],
  thinking: 'default', think_budget: 2048, threshold: 0.8,
  return_reasoning: false, strategy: '', debug: false
})

const SAMPLES = {
  capital: {
    label: '常识问答',
    state: 'Paris is the capital of France.',
    question: 'What is the capital of France?',
    options: ['Paris', 'Berlin', 'Madrid', 'Rome']
  },
  risk: {
    label: '风险打分（0-5）',
    state: 'A colleague looks tired before a long drive.',
    question: 'How risky is it to let them drive alone? Rate 0 (safe) to 5 (very risky).',
    options: ['0', '1', '2', '3', '4', '5']
  },
  robot: {
    label: '机器人指令选择',
    state: 'A mobile robot stands in a corridor. A closed door is 3 meters ahead. The battery is at 41%.',
    question: 'Pick the single next action.',
    options: ['小步前进', '寻路到门口', '原地等待', '请求开门', '返航充电', '环视建图', '尝试推门',
              '上报异常', '呼叫远程接管', '沿墙平移', '切换到视觉伺服', '降低速度慢行', '记录当前位置',
              '尝试绕障', '扫描门把手', '中止任务']
  }
}

const filledOptions = computed(() => form.options.map(o => String(o || '').trim()).filter(Boolean))
const confidence = computed(() => {
  const p = result.value?.probabilities
  return p && p.length ? Math.max(...p) : 0
})
const missing = computed(() => result.value?.debug?.missing_ids || [])

const pct = (v) => (v * 100).toFixed(1) + '%'
// 概率条形图按最大值归一，否则饱和分布（1.0/0.0）下其余项完全看不见相对量级
const barWidth = (p) => {
  const max = Math.max(...(result.value?.probabilities || [1]), 1e-9)
  return Math.max(1.5, (p / max) * 100) + '%'
}

function applySample(k) {
  const s = SAMPLES[k]
  if (!s) return
  form.state = s.state
  form.question = s.question
  form.options = [...s.options]
  result.value = null
}
function addOption() { form.options.push('') }
function removeOption(i) {
  if (form.options.length > 2) form.options.splice(i, 1)
}
function clearOptions() { form.options = ['', ''] }

async function loadInfo() {
  infoLoading.value = true
  lastError.value = ''
  try {
    info.value = await jevInfo()
    if (!info.value.reachable) lastError.value = info.value.error || ''
  } catch (e) {
    info.value = {}
    lastError.value = e.message
    ElMessage.error(e.message)
  } finally { infoLoading.value = false }
}

async function runDecide() {
  if (!form.question.trim()) return ElMessage.warning('请填写问题')
  const opts = filledOptions.value
  if (opts.length < 2) return ElMessage.warning('候选项至少需要 2 条非空文本')
  if (new Set(opts).size !== opts.length) return ElMessage.warning('候选项有重复，概率分布会串位')
  running.value = true
  result.value = null
  try {
    const payload = {
      kind: 'choice', question: form.question.trim(), options: opts,
      thinking: form.thinking, debug: form.debug,
      return_reasoning: form.return_reasoning
    }
    if (form.state.trim()) payload.state = form.state.trim()
    if (form.thinking === 'on') payload.think_budget = form.think_budget
    if (form.thinking === 'auto') payload.threshold = form.threshold
    if (form.strategy) payload.strategy = form.strategy
    result.value = await jevDecide(payload)
  } catch (e) {
    ElMessage.error(e.message)
  } finally { running.value = false }
}

onMounted(() => { applySample('capital'); loadInfo() })
</script>

<style scoped>
/* ============ 顶部 ============ */
.jev-header {
  display: flex; align-items: flex-end; justify-content: space-between;
  gap: 16px; flex-wrap: wrap; margin-bottom: 18px;
}
.jev-hello h1 { margin: 0; font-size: 26px; font-weight: 700; letter-spacing: 0.5px; color: #1f2430; }
.jev-hello .beta {
  margin-left: 8px; font-size: 12px; font-weight: 700; vertical-align: middle;
  color: #b45309; background: rgba(245, 158, 11, 0.14); border: 1px solid rgba(245, 158, 11, 0.3);
  border-radius: 999px; padding: 2px 9px; letter-spacing: 0.6px;
}
.jev-hello p { margin: 6px 0 0; font-size: 13px; color: #8a90a6; max-width: 880px; }
.jev-header-actions { display: flex; align-items: center; gap: 10px; }
.status-tag { font-weight: 600; }
.status-tag :deep(.el-tag__content) { display: flex; align-items: center; gap: 6px; }
.dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }
.dot-on { background: #22c55e; box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.18); }
.dot-off { background: #ef4444; box-shadow: 0 0 0 3px rgba(239, 68, 68, 0.16); }

/* ============ 卡片通用 ============ */
.card-head { display: flex; align-items: center; gap: 8px; font-weight: 600; color: #2f3446; font-size: 14px; }
.card-head .el-icon { color: #6366f1; }
.info-row { margin-bottom: 16px; }
.info-card { margin-bottom: 12px; }
.offline-tip {
  display: flex; gap: 10px; align-items: flex-start; font-size: 13px; color: #b91c1c;
  background: rgba(239, 68, 68, 0.06); border: 1px dashed rgba(239, 68, 68, 0.3);
  border-radius: 10px; padding: 12px 14px;
}
.offline-tip .el-icon { color: #ef4444; font-size: 16px; margin-top: 1px; }
.notice { margin-top: 12px; }
.notice-title { font-size: 12.5px; font-weight: 700; color: #6b7188; margin-bottom: 6px; letter-spacing: 0.4px; }
.notice ul { margin: 0; padding-left: 18px; }
.notice li { font-size: 12px; color: #6b7188; line-height: 1.85; }
.notice b { color: #4338ca; }
.tip-ic { color: #a5abc4; margin-left: 4px; cursor: help; vertical-align: -2px; }

/* ============ 测试台 ============ */
.bench { display: grid; gap: 16px; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); align-items: start; }
@media (max-width: 1180px) { .bench { grid-template-columns: 1fr; } }
.bench-card :deep(.el-card__body) { padding-top: 14px; }
.bench-form :deep(.el-form-item) { margin-bottom: 14px; }
.adv { margin: 2px 0 12px; }
.adv :deep(.el-collapse-item__header) { font-size: 13px; color: #6b7188; }
.inline-tip { font-size: 12px; margin-left: 10px; }
.bench-actions { display: flex; align-items: center; gap: 14px; padding-top: 4px; }

.opts { width: 100%; display: flex; flex-direction: column; gap: 8px; }
.opt-row { display: flex; align-items: center; gap: 8px; }
.opt-idx {
  width: 24px; height: 24px; flex: none; border-radius: 7px; font-size: 12px;
  display: flex; align-items: center; justify-content: center;
  background: rgba(99, 102, 241, 0.09); color: #6366f1; border: 1px solid rgba(99, 102, 241, 0.16);
}
.opt-foot { display: flex; align-items: center; gap: 6px; margin-top: 2px; }

/* ============ 结果区 ============ */
.result-empty {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  gap: 12px; min-height: 220px; color: #9aa0b5; font-size: 13px;
}
.choice-box {
  background: var(--dh-gradient-soft); border: 1px solid rgba(99, 102, 241, 0.16);
  border-radius: 12px; padding: 14px 16px; margin-bottom: 12px;
}
.choice-label { font-size: 12px; color: #7c8298; letter-spacing: 0.5px; }
.choice-value {
  margin-top: 4px; font-size: 22px; font-weight: 700; color: #4338ca; word-break: break-word;
}
.choice-meta { margin-top: 10px; display: flex; gap: 8px; }
.warn-box {
  display: flex; gap: 8px; align-items: flex-start; font-size: 12.5px; color: #b45309;
  background: rgba(245, 158, 11, 0.09); border: 1px dashed rgba(245, 158, 11, 0.35);
  border-radius: 10px; padding: 10px 12px; margin-bottom: 12px; line-height: 1.7;
}
.warn-box .el-icon { color: #f59e0b; margin-top: 2px; flex: none; }
.prob-title { font-size: 12.5px; font-weight: 700; color: #6b7188; margin: 6px 0 8px; letter-spacing: 0.4px; }
.prob-list { display: flex; flex-direction: column; gap: 6px; max-height: 340px; overflow-y: auto; }
.prob-row {
  display: grid; grid-template-columns: 26px minmax(60px, 26%) 1fr 56px;
  align-items: center; gap: 8px; padding: 4px 6px; border-radius: 8px;
  font-size: 12.5px; color: #4b5163;
}
.prob-row.picked { background: rgba(99, 102, 241, 0.08); font-weight: 600; color: #4338ca; }
.prob-idx { color: #a5abc4; font-size: 11.5px; }
.prob-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.prob-bar { height: 9px; border-radius: 6px; background: rgba(99, 102, 241, 0.08); overflow: hidden; }
.prob-bar i { display: block; height: 100%; border-radius: 6px; background: linear-gradient(90deg, #8f91f5, #6366f1); transition: width 0.35s ease; }
.prob-row.picked .prob-bar i { background: linear-gradient(90deg, #6366f1, #06b6d4); }
.prob-val { text-align: right; color: #6b7188; font-size: 12px; }
.think-box { background: #f7f8fd; border: 1px solid #eceef7; border-radius: 10px; padding: 10px 12px; margin-bottom: 12px; }
.reasoning {
  margin: 8px 0 0; padding: 10px 12px; background: #fff; border-radius: 8px;
  border: 1px solid #eceef7; font-size: 12px; line-height: 1.7; color: #4b5163;
  white-space: pre-wrap; word-break: break-word; max-height: 260px; overflow-y: auto;
}
.raw {
  margin: 0; padding: 10px 12px; background: #f7f8fd; border: 1px solid #eceef7;
  border-radius: 8px; font-size: 11.5px; line-height: 1.6; color: #4b5163;
  max-height: 320px; overflow: auto;
}
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.muted { color: #8a90a5; }
</style>
