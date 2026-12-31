<template>
  <div class="fade-up">
    <div class="page-card">
      <div class="toolbar">
        <div class="card-title">
          <el-icon><Microphone /></el-icon>TTS自动化测试
          <span class="count-chip">{{ total }}</span>
        </div>
        <div class="toolbar-right">
          <el-button :icon="Refresh" round plain @click="load">刷新</el-button>
          <el-button type="primary" round @click="openAdd">
            <el-icon style="margin-right:4px"><Plus /></el-icon>新建测试任务
          </el-button>
        </div>
      </div>
      <div class="tip-bar">
        <el-icon><InfoFilled /></el-icon>
        <span>多个插件及多条文本均按顺序串行调用 MiniMax API，仅判断是否返回非空音频，不调用判定模型；仅定时运行推送钉钉，手动运行不刷群</span>
      </div>

      <el-table :data="rows" v-loading="loading" stripe style="width: 100%"
                :header-cell-style="{ fontWeight: 600 }">
        <el-table-column prop="id" label="ID" width="64">
          <template #default="{ row }"><span class="mono">#{{ row.id }}</span></template>
        </el-table-column>
        <el-table-column prop="name" label="任务名称" min-width="170">
          <template #default="{ row }">
            <div class="name-main" :title="row.desc || row.name">{{ row.name }}</div>
            <div v-if="row.desc" class="name-desc" :title="row.desc">{{ row.desc }}</div>
          </template>
        </el-table-column>
        <el-table-column label="任务类型" width="90" align="center">
          <template #default="{ row }">
            <el-tag size="small" type="primary" effect="plain">{{ row.task_type || 'TTS' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="TTS插件" min-width="190">
          <template #default="{ row }">
            <el-tag v-for="pid in (row.plugin_ids || []).slice(0, 3)" :key="pid" size="small"
                    effect="plain" class="plug-tag">{{ pluginName(pid) }}</el-tag>
            <span v-if="(row.plugin_ids || []).length > 3" class="muted">
              等 {{ row.plugin_ids.length }} 个</span>
            <span v-if="!(row.plugin_ids || []).length" class="muted">未配置</span>
          </template>
        </el-table-column>
        <el-table-column label="定时" width="165">
          <template #default="{ row }">
            <template v-if="row.schedule_enabled && row.schedule_status === 'pending'">
              <el-tag size="small" type="primary" effect="light">每天 {{ (row.schedule_time || '').slice(11, 16) }}</el-tag>
              <el-tag v-if="row.notify_dingtalk" size="small" type="success" effect="plain">钉钉</el-tag>
            </template>
            <el-tag v-else-if="row.schedule_status === 'running'" size="small" type="warning" effect="light">运行中</el-tag>
            <el-tag v-else-if="row.schedule_enabled" size="small" type="info" effect="light">已暂停</el-tag>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="最近结果" width="175">
          <template #default="{ row }">
            <template v-if="row.last_summary">
              <span :class="row.last_summary.fail ? 'res-bad' : 'res-ok'">
                {{ row.last_summary.ok }}/{{ row.last_summary.total }} 成功</span>
              <div class="sub-time">{{ row.last_run_time }} ·
                {{ row.last_trigger === 'scheduled' ? '定时' : '手动' }}</div>
            </template>
            <span v-else class="muted">未运行</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="430" fixed="right">
          <template #default="{ row }">
            <div class="op-btns">
              <el-button size="small" round type="primary" :loading="running === row.id"
                         :disabled="!canRun(row) || runningBusy" @click="onRun(row)">
                {{ running === row.id ? '运行中…' : '立即测试' }}
              </el-button>
              <el-button size="small" round plain :disabled="!row.last_summary" @click="openReport(row)">结果</el-button>
              <el-button size="small" round plain @click="openHistory(row)">历史</el-button>
              <el-button size="small" round plain :disabled="!row.last_summary" @click="onDownloadPdf(row)">PDF</el-button>
              <el-button size="small" round plain :disabled="!canEdit(row)" @click="openEdit(row)">编辑</el-button>
              <el-button size="small" round plain type="danger" :disabled="!canEdit(row)" @click="onDelete(row)">删除</el-button>
            </div>
          </template>
        </el-table-column>
        <template #empty>
          <div class="empty">
            <el-icon :size="36" color="#c0c6d9"><Box /></el-icon>
            <p>暂无 TTS 测试任务，点击右上角新建一个吧</p>
          </div>
        </template>
      </el-table>
    </div>

    <!-- 新建 / 编辑任务 -->
    <el-dialog v-model="formVisible" :title="editingId ? '编辑TTS测试任务' : '新建TTS测试任务'"
               width="720px" destroy-on-close append-to-body>
      <el-form :model="form" label-width="110px" ref="formRef">
        <el-form-item label="任务名称" prop="name"
                      :rules="[{ required: true, message: '名称不能为空', trigger: 'blur' }]">
          <el-input v-model="form.name" placeholder="如：MiniMax 日常语音合成测试" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="form.desc" placeholder="简短描述（可选）" />
        </el-form-item>
        <el-form-item label="任务类型">
          <el-tag type="primary" effect="plain">TTS</el-tag>
          <span class="field-hint" style="margin-left: 10px">复用通用测试任务接口</span>
        </el-form-item>
        <el-form-item label="TTS插件" prop="plugin_ids"
                      :rules="[{ required: true, message: '至少选择一个 TTS 个性插件', trigger: 'change' }]">
          <el-select v-model="form.plugin_ids" multiple filterable style="width: 100%"
                     placeholder="可多选，按顺序串行调用">
            <el-option v-for="p in ttsPlugins" :key="p.id" :value="p.id"
                       :label="`#${p.id} ${p.name}（${p.base_plugin_name || 'TTS'}）`" />
          </el-select>
          <div class="field-hint">仅显示你可见的 MiniMax 个性插件；已选 {{ form.plugin_ids.length }} 个</div>
        </el-form-item>
        <el-form-item label="待合成文本">
          <div style="width: 100%">
            <div v-for="(p, i) in form.test_prompts" :key="i" class="rule-row">
              <span class="turn-chip">文本{{ i + 1 }}</span>
              <el-input v-model="form.test_prompts[i]" type="textarea"
                        :autosize="{ minRows: 1, maxRows: 4 }" style="flex: 1"
                        placeholder="请输入要合成的文本" />
              <el-button :icon="Delete" circle plain type="danger" size="small"
                         :disabled="form.test_prompts.length <= 1"
                         @click="form.test_prompts.splice(i, 1)" />
            </div>
            <el-button size="small" round plain :icon="Plus"
                       :disabled="form.test_prompts.length >= 10"
                       @click="form.test_prompts.push('')">
              添加文本（{{ form.test_prompts.length }}/10）
            </el-button>
            <div class="field-hint">
              至少填写一条，最多 10 条；多条文本会按顺序串行合成，每条只检查是否返回非空音频。
            </div>
          </div>
        </el-form-item>

        <el-form-item label="定时运行">
          <el-switch v-model="form.schedule_enabled" />
          <el-time-picker v-if="form.schedule_enabled" v-model="form.daily_time"
                          value-format="HH:mm:ss" placeholder="每天运行时刻"
                          style="margin-left: 12px; width: 160px" />
          <div class="field-hint" style="width: 100%">
            每天重复任务：每天到该时刻后台自动运行一次，首次运行为最近的一个该时刻。{{ editingScheduleTip }}
          </div>
        </el-form-item>

        <el-form-item label="钉钉播报">
          <el-switch v-model="form.notify_dingtalk" />
          <div class="field-hint" style="width: 100%">
            仅定时运行结束后推送钉钉；手动运行不刷群。群地址由后台配置决定。
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="formVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitForm">保存</el-button>
      </template>
    </el-dialog>

    <!-- 测试结果 -->
    <el-dialog v-model="reportVisible" title="TTS测试结果" width="860px" append-to-body top="5vh">
      <div v-loading="reportLoading">
        <div v-if="report" class="report-head">
          <span class="mono">任务 #{{ report.task_id }} {{ report.task_name }}</span>
          <el-divider direction="vertical" />
          运行 {{ report.run_time }} · {{ report.trigger === 'scheduled' ? '定时' : '手动' }}
          <el-divider direction="vertical" />
          <span :class="(report.summary || {}).fail ? 'res-bad' : 'res-ok'" style="font-weight: 600">
            {{ (report.summary || {}).ok || 0 }}/{{ (report.summary || {}).total || 0 }} 成功</span>
          <el-button size="small" round plain style="margin-left: 10px" @click="onExportReportPdf">导出 PDF</el-button>
        </div>
        <div v-if="report" class="tip-bar" style="margin-top: 10px">
          <el-icon><InfoFilled /></el-icon>
          待合成文本（{{ (report.prompts || []).length }} 条）：
          <span v-for="(p, i) in (report.prompts || [])" :key="i" class="prompt-item">
            第{{ i + 1 }}条「{{ p }}」</span>
        </div>
        <el-collapse v-if="report" v-model="expanded" style="margin-top: 10px">
          <el-collapse-item v-for="(it, index) in (report.items || [])" :key="it.plugin_id || index"
                            :name="it.plugin_id || index">
            <template #title>
              <el-tag :type="it.ok ? 'success' : 'danger'" size="small" effect="dark" style="margin-right: 8px">
                {{ it.ok ? '非空音频' : '失败' }}</el-tag>
              <span class="mono">#{{ it.plugin_id }}</span>
              <span style="margin-left: 6px">{{ it.plugin_name }}</span>
              <span class="muted" style="margin-left: auto; font-size: 12px">
                {{ it.seconds != null ? `耗时 ${it.seconds}s` : '' }}</span>
            </template>
            <div v-if="it.error" class="err-line">错误：{{ it.error }}</div>
            <div v-if="(it.calls || []).length">
              <div class="sec-label">逐条合成结果（按顺序）</div>
              <div v-for="call in it.calls" :key="call.index" class="turn-block">
                <div class="turn-q">文本{{ call.index }}：{{ call.text }}</div>
                <div :class="call.ok ? 'res-ok' : 'err-line'" style="margin: 2px 0 0">
                  {{ call.ok ? `通过，音频 ${call.audio_bytes || 0} 字节` : `失败：${call.error || '未知错误'}` }}
                </div>
              </div>
            </div>
            <div v-if="!it.error && !(it.calls || []).length" class="muted">仅记录调用状态</div>
          </el-collapse-item>
        </el-collapse>
      </div>
      <template #footer>
        <el-button type="primary" @click="reportVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- 历史测试记录 -->
    <el-dialog v-model="historyVisible" title="TTS历史测试记录" width="860px" append-to-body top="6vh">
      <div v-loading="historyLoading">
        <div class="report-head" style="margin-bottom: 10px">
          <span class="mono">任务 #{{ historyTask?.id }} {{ historyTask?.name }}</span>
          <el-divider direction="vertical" />
          共 {{ historyTotal }} 次运行
        </div>
        <el-table :data="historyRows" stripe style="width: 100%"
                  :header-cell-style="{ fontWeight: 600 }">
          <el-table-column prop="run_time" label="运行时间" width="180" />
          <el-table-column label="触发方式" width="110">
            <template #default="{ row }">
              <el-tag size="small" :type="row.trigger === 'scheduled' ? 'primary' : 'info'" effect="light">
                {{ row.trigger === 'scheduled' ? '定时' : '手动' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="结果" width="140">
            <template #default="{ row }">
              <span v-if="row.summary" :class="row.summary.fail ? 'res-bad' : 'res-ok'" style="font-weight: 600">
                {{ row.summary.ok }}/{{ row.summary.total }} 成功</span>
              <span v-else class="muted">—</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="180" fixed="right">
            <template #default="{ row }">
              <el-button size="small" round plain @click="viewRunReport(row)">查看结果</el-button>
              <el-button size="small" round plain @click="onDownloadRunPdf(row)">PDF</el-button>
            </template>
          </el-table-column>
          <template #empty>
            <div class="empty"><el-icon :size="36" color="#c0c6d9"><Box /></el-icon><p>该任务暂无历史运行记录</p></div>
          </template>
        </el-table>
        <div v-if="historyTotal > historySize" class="pager">
          <el-pagination background layout="prev, pager, next" :total="historyTotal"
                         :page-size="historySize" :current-page="historyPage"
                         @current-change="onHistoryPage" />
        </div>
      </div>
      <template #footer>
        <el-button type="primary" @click="historyVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Plus, Delete, Box, Microphone, InfoFilled } from '@element-plus/icons-vue'
import { customPluginList, llmTestTaskList, llmTestTaskGet, llmTestTaskAdd,
         llmTestTaskUpdate, llmTestTaskDelete, llmTestTaskRun, llmTestReportPdf,
         llmTestTaskRuns, llmTestRunGet, llmTestRunPdf } from '@/api'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const rows = ref([])
const total = ref(0)
const loading = ref(false)
const running = ref(null)
const runningBusy = ref(false)
const ttsPlugins = ref([])

const pluginName = (pid) => {
  const p = ttsPlugins.value.find((x) => x.id === pid)
  return p ? p.name : `#${pid}`
}
// 与 LLM 页面一致：仅创建者可改/删，创建者或管理员可运行
const canEdit = (row) => row.owner_id === auth.id
const canRun = (row) => canEdit(row) || auth.isAdmin

async function load() {
  loading.value = true
  try {
    const [pl, tasks] = await Promise.all([customPluginList('TTS'), llmTestTaskList('TTS')])
    // 当前 TTS 自动化测试仅支持 MiniMax，不在下拉中展示其他 Provider。
    ttsPlugins.value = (pl.rows || []).filter((p) => p.base_plugin_name === 'minimax')
    const taskRows = tasks.rows || []
    // 后端应按 task_type=TTS 过滤；响应若明确带类型，再做一次防御性过滤。
    const hasTaskType = taskRows.some((row) => row.task_type != null)
    rows.value = hasTaskType ? taskRows.filter((row) => row.task_type === 'TTS') : taskRows
    total.value = rows.value.length
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

onMounted(load)

// ===================== 新建 / 编辑 =====================
const formVisible = ref(false)
const formRef = ref()
const submitting = ref(false)
const editingId = ref(null)
const editingStatus = ref(null)
const form = reactive({ task_type: 'TTS', name: '', desc: '', plugin_ids: [], test_prompts: [''],
                        schedule_enabled: false, daily_time: null, notify_dingtalk: true })
const editingScheduleTip = computed(() => editingId.value
  ? (editingStatus.value === 'running' ? '该任务正在定时运行中，稍后再改。' : '') : '保存后每天到点自动执行。')

function openAdd() {
  editingId.value = null
  editingStatus.value = null
  Object.assign(form, { task_type: 'TTS', name: '', desc: '', plugin_ids: [], test_prompts: [''],
                        schedule_enabled: false, daily_time: null, notify_dingtalk: true })
  formVisible.value = true
}

function openEdit(row) {
  editingId.value = row.id
  editingStatus.value = row.schedule_status
  const prompts = (row.test_prompts || []).length ? [...row.test_prompts] : ['']
  Object.assign(form, {
    task_type: 'TTS', name: row.name, desc: row.desc || '', plugin_ids: [...(row.plugin_ids || [])],
    test_prompts: prompts, schedule_enabled: !!row.schedule_enabled,
    notify_dingtalk: row.notify_dingtalk !== false,
    daily_time: row.schedule_time ? row.schedule_time.slice(11, 19) : null })
  formVisible.value = true
}

// 由「每天 HH:mm:ss」算首次运行时间：今天该时刻未过用今天，否则明天
function firstDailyTime(hms) {
  const today = new Date()
  const [h, m, s] = hms.split(':').map(Number)
  const t = new Date(today.getFullYear(), today.getMonth(), today.getDate(), h, m, s)
  if (t.getTime() <= Date.now() + 30000) t.setDate(t.getDate() + 1)
  const p = (n) => String(n).padStart(2, '0')
  return `${t.getFullYear()}-${p(t.getMonth() + 1)}-${p(t.getDate())} ${p(h)}:${p(m)}:${p(s)}`
}

function str(v) { return v == null ? '' : String(v) }

async function submitForm() {
  if (submitting.value) return
  try {
    await formRef.value.validate()
  } catch (e) {
    ElMessage.error('请检查必填项')
    return
  }
  const prompts = form.test_prompts.map((p) => str(p).trim()).filter(Boolean)
  if (!prompts.length) { ElMessage.error('请至少填写一条待合成文本'); return }
  if (prompts.length !== form.test_prompts.length) {
    ElMessage.error('待合成文本不能为空行，请填写或删除空行')
    return
  }
  if (prompts.length > 10) { ElMessage.error('待合成文本最多 10 条'); return }
  if (form.schedule_enabled && !form.daily_time) { ElMessage.error('请选择每天运行时刻'); return }
  const payload = {
    task_type: 'TTS', name: form.name, desc: form.desc || null, plugin_ids: form.plugin_ids,
    test_prompts: prompts, schedule_enabled: form.schedule_enabled,
    schedule_time: form.schedule_enabled ? firstDailyTime(form.daily_time) : null,
    notify_dingtalk: !!form.notify_dingtalk }
  submitting.value = true
  try {
    if (editingId.value) {
      await llmTestTaskUpdate(editingId.value, payload)
      ElMessage.success('更新成功')
    } else {
      await llmTestTaskAdd(payload)
      ElMessage.success('创建成功')
    }
    formVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

async function onDelete(row) {
  try {
    await ElMessageBox.confirm(`确认删除测试任务「${row.name}」？`, '提示', { type: 'warning' })
  } catch (e) { return }
  try {
    await llmTestTaskDelete(row.id, 'TTS')
    ElMessage.success('已删除')
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  }
}

// ===================== 立即运行 / 结果 =====================
async function onRun(row) {
  if (runningBusy.value || !canRun(row)) return
  runningBusy.value = true
  running.value = row.id
  const msg = ElMessage({ message: `任务「${row.name}」运行中，插件或文本较多时可能需要几分钟…`,
                          type: 'info', duration: 0 })
  try {
    const report = await llmTestTaskRun(row.id, 'TTS')
    showReport(report)
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    msg.close()
    runningBusy.value = false
    running.value = null
  }
}

const reportVisible = ref(false)
const reportLoading = ref(false)
const report = ref(null)
const expanded = ref([])
function showReport(rep) {
  report.value = rep
  expanded.value = (rep.items || []).map((item, index) => item.plugin_id || index)
  reportVisible.value = true
}

async function openReport(row) {
  reportVisible.value = true
  reportLoading.value = true
  report.value = null
  try {
    const data = await llmTestTaskGet(row.id, 'TTS')
    if (!data.last_report) { ElMessage.warning('该任务还没有测试结果'); reportVisible.value = false; return }
    showReport(data.last_report)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    reportLoading.value = false
  }
}

// ===================== 历史测试记录 =====================
const historyVisible = ref(false)
const historyLoading = ref(false)
const historyTask = ref(null)
const historyRows = ref([])
const historyTotal = ref(0)
const historyPage = ref(1)
const historySize = 10

async function loadHistory() {
  historyLoading.value = true
  try {
    const data = await llmTestTaskRuns(historyTask.value.id,
                                       { limit: historySize, offset: (historyPage.value - 1) * historySize }, 'TTS')
    historyRows.value = data.rows || []
    historyTotal.value = data.total || 0
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    historyLoading.value = false
  }
}

function openHistory(row) {
  historyTask.value = row
  historyPage.value = 1
  historyRows.value = []
  historyTotal.value = 0
  historyVisible.value = true
  loadHistory()
}

function onHistoryPage(p) {
  historyPage.value = p
  loadHistory()
}

async function viewRunReport(run) {
  reportVisible.value = true
  reportLoading.value = true
  report.value = null
  try {
    const data = await llmTestRunGet(run.id, 'TTS')
    if (!data.report) { ElMessage.warning('该历史记录缺少报告内容'); reportVisible.value = false; return }
    showReport(data.report)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    reportLoading.value = false
  }
}

// 触发浏览器下载（responseType=blob；后端出错时拿到的其实是一段 JSON 错误体）
async function triggerDownload(blob, filename) {
  if (blob.type && blob.type.includes('json')) {
    try {
      const j = JSON.parse(await blob.text())
      ElMessage.error(j.msg || '报告下载失败')
    } catch (e) {
      ElMessage.error('报告下载失败')
    }
    return
  }
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

// ===================== PDF 下载 =====================
async function onDownloadPdf(row) {
  try {
    const blob = await llmTestReportPdf(row.id, 'TTS')
    await triggerDownload(blob, `TTS测试报告_${row.name || row.id}.pdf`)
  } catch (e) {
    ElMessage.error(e.message)
  }
}

// 历史列表里某一次运行的报告
async function onDownloadRunPdf(run) {
  try {
    const blob = await llmTestRunPdf(run.id, 'TTS')
    await triggerDownload(blob, `TTS测试报告_${run.task_name || run.task_id}_${run.run_time}.pdf`)
  } catch (e) {
    ElMessage.error(e.message)
  }
}

// 报告弹窗「导出 PDF」：有 run_id 走该次历史精确下载，否则退回任务最近一次
async function onExportReportPdf() {
  const rep = report.value
  if (!rep) return
  try {
    const blob = rep.run_id ? await llmTestRunPdf(rep.run_id, 'TTS')
                            : await llmTestReportPdf(rep.task_id, 'TTS')
    await triggerDownload(blob, `TTS测试报告_${rep.task_name || rep.task_id}_${rep.run_time || ''}.pdf`)
  } catch (e) {
    ElMessage.error(e.message)
  }
}
</script>

<style scoped>
.toolbar { display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px; gap: 10px; flex-wrap: wrap; }
.toolbar-right { display: flex; gap: 10px; align-items: center; margin-left: auto; }
.card-title { display: flex; align-items: center; gap: 7px; font-size: 15px; font-weight: 650; color: #3b3f52; }
.card-title .el-icon { color: #6366f1; }
.count-chip {
  background: linear-gradient(135deg, #6366f1, #06b6d4); color: #fff;
  font-size: 11.5px; padding: 1px 9px; border-radius: 999px; font-weight: 600;
}
.tip-bar {
  display: flex; align-items: center; gap: 6px;
  background: linear-gradient(90deg, rgba(99, 102, 241, 0.06), transparent);
  border-left: 3px solid #6366f1;
  color: #5a607a; font-size: 12px; padding: 8px 12px; border-radius: 8px; margin-bottom: 14px;
}
.mono { font-family: ui-monospace, "SF Mono", Consolas, monospace; color: #6366f1; }
.muted { color: #8a90a5; }
.empty { padding: 30px 0; text-align: center; color: #98a0b3; font-size: 13px; }
.field-hint { font-size: 11.5px; color: #98a0b3; line-height: 1.6; }
.plug-tag { margin-right: 4px; max-width: 150px; overflow: hidden; text-overflow: ellipsis; }
.sub-time { font-size: 11px; color: #98a0b3; }
.name-main { font-size: 13px; color: #3b3f52; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.name-desc { font-size: 11.5px; color: #98a0b3; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.res-ok { color: #1a9c56; }
.res-bad { color: #d64541; }
.rule-row { display: flex; gap: 8px; align-items: center; margin-bottom: 8px; }
.turn-chip { flex: none; font-size: 11.5px; color: #6366f1; background: rgba(99, 102, 241, 0.08);
  border-radius: 999px; padding: 2px 8px; }
.prompt-item { margin-right: 8px; }
.turn-block { margin-bottom: 8px; }
.turn-q { font-size: 12.5px; color: #3b3f52; font-weight: 600; margin-bottom: 3px; }
.op-btns { display: flex; align-items: center; flex-wrap: nowrap; gap: 0; }
.op-btns .el-button + .el-button { margin-left: 8px; }
.pager { display: flex; justify-content: center; margin-top: 12px; }
.report-head { display: flex; align-items: center; font-size: 13px; color: #3b3f52; flex-wrap: wrap; }
.sec-label { font-size: 12px; color: #8a90a5; margin: 8px 0 4px; }
.err-line { color: #d64541; font-size: 12.5px; margin: 6px 0; }
.audio-line { font-size: 12px; color: #5a607a; margin: 6px 0; word-break: break-all; }
.audio-line a { color: #6366f1; }
.content-pre {
  margin: 0; max-height: 220px; overflow: auto;
  font-family: ui-monospace, "SF Mono", Consolas, monospace;
  font-size: 12px; line-height: 1.55; color: #3b3f52;
  background: #f6f7fb; border: 1px solid #e6e9f2; border-radius: 8px;
  padding: 8px 12px; white-space: pre-wrap; word-break: break-all;
}
</style>
