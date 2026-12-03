<template>
  <div class="settings-page fade-up">
    <div class="page-head">
      <h1>设置</h1>
      <p class="muted">API Key 归属本账号、各模块开放接口共用。外部系统凭 Key 即可调用知识库检索、文档查询与上传解析等对外接口。</p>
    </div>

    <div class="section page-card">
      <div class="section-head">
        <div>
          <div class="section-title">API Key</div>
          <div class="muted">每个 Key 归属当前账号，可访问该账号有权的开放接口（当前为知识库）；明文密钥只在创建时显示一次，请妥善保管。</div>
        </div>
        <el-button type="primary" round @click="openAdd">
          <el-icon style="margin-right:4px"><Plus /></el-icon>生成 API Key
        </el-button>
      </div>

      <el-table :data="keys" v-loading="loading" style="width:100%"
                :header-cell-style="{ fontWeight: 600, background: '#fafbff' }">
        <el-table-column label="备注名" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.name || '默认密钥' }}</template>
        </el-table-column>
        <el-table-column label="密钥" width="180">
          <template #default="{ row }">
            <span class="mono key-preview">{{ row.key_prefix }}••••••••••</span>
          </template>
        </el-table-column>
        <el-table-column v-if="auth.isAdmin" label="归属" width="120">
          <template #default="{ row }">
            <el-tag v-if="row.created_by === auth.id" size="small" type="success" effect="light" round>我的</el-tag>
            <span v-else class="muted">{{ row.owner_name || ('用户#' + row.created_by) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'info'" size="small" effect="light" round>
              {{ row.status === 1 ? '启用' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最近使用" width="170">
          <template #default="{ row }">{{ row.last_used_time || '从未使用' }}</template>
        </el-table-column>
        <el-table-column label="创建时间" width="170">
          <template #default="{ row }">{{ row.create_time || '—' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="150" align="right" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button size="small" text :type="row.status === 1 ? 'warning' : 'success'"
                         :disabled="!canOperate(row)" @click="toggle(row)">
                {{ row.status === 1 ? '停用' : '启用' }}
              </el-button>
              <el-button size="small" text type="danger" :disabled="!canOperate(row)"
                         @click="onDelete(row)">删除</el-button>
            </div>
          </template>
        </el-table-column>
        <template #empty>
          <div class="empty">
            <el-icon :size="34" color="#c0c6d9"><Key /></el-icon>
            <p>还没有 API Key，点击「生成 API Key」开始</p>
          </div>
        </template>
      </el-table>
    </div>

    <!-- 生成结果弹窗 -->
    <el-dialog v-model="createdVisible" title="API Key 已生成" width="560px" :close-on-click-modal="false">
      <el-alert type="warning" :closable="false" show-icon
                title="明文密钥仅此一次可见，关闭后无法再次查看，请立即复制保存。"
                style="margin-bottom:14px" />
      <div class="key-row">
        <el-input :model-value="createdKey" readonly class="mono" />
        <el-button type="primary" round @click="copy(createdKey)">复制</el-button>
      </div>
      <template #footer>
        <el-button round type="primary" @click="createdVisible = false">我已保存</el-button>
      </template>
    </el-dialog>

    <!-- 新增对话框 -->
    <el-dialog v-model="addVisible" title="生成 API Key" width="460px" destroy-on-close>
      <el-form label-width="80px" @submit.prevent>
        <el-form-item label="备注名">
          <el-input v-model="newName" placeholder="如：产线质检系统（可选）" maxlength="64" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button round @click="addVisible = false">取消</el-button>
        <el-button type="primary" round :loading="creating" @click="doCreate">生成</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Key } from '@element-plus/icons-vue'
import { apiKeyList, apiKeyAdd, apiKeyStatus, apiKeyDelete } from '@/api'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()

const keys = ref([])
const loading = ref(false)
// 仅本人可停/删自己的 key；admin 可见全部但只操作自己的（与后端口径一致）
const canOperate = (row) => row.created_by === auth.id

async function loadKeys() {
  loading.value = true
  try {
    const data = await apiKeyList()
    keys.value = data.rows || []
  } catch (e) { ElMessage.error(e.message) } finally { loading.value = false }
}

const addVisible = ref(false)
const creating = ref(false)
const newName = ref('')
function openAdd() { newName.value = ''; addVisible.value = true }
async function doCreate() {
  creating.value = true
  try {
    const data = await apiKeyAdd({ name: newName.value.trim() || null })
    addVisible.value = false
    createdKey.value = data.api_key
    createdVisible.value = true
    loadKeys()
  } catch (e) { ElMessage.error(e.message) } finally { creating.value = false }
}

const createdVisible = ref(false)
const createdKey = ref('')

async function toggle(row) {
  const next = row.status === 1 ? 0 : 1
  try {
    await apiKeyStatus(row.id, next)
    row.status = next
    ElMessage.success(next === 1 ? '已启用' : '已停用')
  } catch (e) { ElMessage.error(e.message) }
}

async function onDelete(row) {
  try {
    await ElMessageBox.confirm(`删除 API Key「${row.name || '默认密钥'}」后，使用该 Key 的外部系统将立即失去访问权限。`,
      '确认删除', { type: 'warning', confirmButtonText: '确认删除', confirmButtonClass: 'el-button--danger' })
  } catch { return }
  try {
    await apiKeyDelete(row.id)
    ElMessage.success('已删除')
    loadKeys()
  } catch (e) { ElMessage.error(e.message) }
}

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制到剪贴板')
  } catch {
    ElMessage.warning('浏览器不允许自动复制，请手动选中复制')
  }
}

onMounted(loadKeys)
</script>

<style scoped>
.page-head { margin-bottom: 20px; }
.page-head h1 { margin: 0; font-size: 24px; font-weight: 700; color: #1f2430; }
.page-head p { margin: 6px 0 0; font-size: 13px; }

.section { padding: 22px 24px; margin-bottom: 18px; }
.section-head {
  display: flex; align-items: flex-start; justify-content: space-between;
  gap: 16px; margin-bottom: 18px; flex-wrap: wrap;
}
.section-title { font-size: 16px; font-weight: 600; color: #23283b; margin-bottom: 4px; }

.mono { font-family: 'JetBrains Mono', 'SFMono-Regular', Consolas, monospace; }
.key-preview { color: #6b7188; letter-spacing: 0.5px; }
.row-actions { display: flex; align-items: center; justify-content: flex-end; gap: 2px; white-space: nowrap; }
.row-actions :deep(.el-button + .el-button) { margin-left: 0; }

.empty { text-align: center; color: #9aa0b5; padding: 24px 0; }
.empty p { margin: 10px 0 0; font-size: 13px; }

.key-row { display: flex; gap: 10px; align-items: center; }
</style>
