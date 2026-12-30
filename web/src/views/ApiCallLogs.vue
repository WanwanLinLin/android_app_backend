<template>
  <div class="fade-up">
    <div class="page-card">
      <div class="toolbar">
        <div class="card-title">
          <el-icon><List /></el-icon>API调用日志
          <span class="count-chip">{{ total }}</span>
        </div>
        <div class="toolbar-right">
          <span class="order-hint">默认按调用时间倒序</span>
          <el-button :icon="Refresh" round plain @click="load">刷新</el-button>
        </div>
      </div>

      <el-table :data="rows" v-loading="loading" stripe style="width: 100%"
                :header-cell-style="{ fontWeight: 600 }">
        <el-table-column prop="id" label="ID" width="70">
          <template #default="{ row }"><span class="mono">#{{ row.id }}</span></template>
        </el-table-column>
        <el-table-column label="端点描述" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">
            <div class="endpoint-desc">{{ row.endpoint_desc || row.endpoint_name || '—' }}</div>
            <div class="endpoint-meta">#{{ row.endpoint_id }} · {{ row.endpoint_name }}</div>
          </template>
        </el-table-column>
        <el-table-column label="API Key" min-width="190" show-overflow-tooltip>
          <template #default="{ row }">
            <div class="key-title">
              <span class="key-prefix">{{ row.key_prefix || '—' }}</span>
              <span v-if="row.api_key_name" class="key-name">{{ row.api_key_name }}</span>
            </div>
            <div class="endpoint-desc">Key #{{ row.api_key_id }}<span v-if="row.owner_name"> · {{ row.owner_name }}</span></div>
          </template>
        </el-table-column>
        <el-table-column label="协议" width="80" align="center">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ (row.protocol || '').toUpperCase() }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="call_time" label="调用时间" width="170" />
        <el-table-column label="调用时长" width="120" align="right">
          <template #default="{ row }"><span class="duration">{{ row.duration_ms }} ms</span></template>
        </el-table-column>
        <template #empty>
          <div class="empty">
            <el-icon :size="36" color="#c0c6d9"><Box /></el-icon>
            <p>暂无 API 调用日志</p>
          </div>
        </template>
      </el-table>

      <div class="pager" v-if="total > 0">
        <el-pagination background layout="total, sizes, prev, pager, next"
                       :total="total" v-model:current-page="query.page" v-model:page-size="query.size"
                       :page-sizes="[10, 20, 50, 100]" @current-change="load" @size-change="reload" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh, Box, List } from '@element-plus/icons-vue'
import { proxyCallLogList } from '@/api'

const rows = ref([])
const total = ref(0)
const loading = ref(false)
const query = reactive({ page: 1, size: 20 })

async function load() {
  loading.value = true
  try {
    const data = await proxyCallLogList({ page: query.page, size: query.size })
    rows.value = data?.rows || []
    total.value = data?.total || 0
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function reload() {
  query.page = 1
  load()
}

onMounted(load)
</script>

<style scoped>
.toolbar { display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px; gap: 10px; flex-wrap: wrap; }
.toolbar-right { display: flex; gap: 10px; align-items: center; margin-left: auto; }
.order-hint { font-size: 12px; color: #98a0b3; }
.card-title { display: flex; align-items: center; gap: 7px; font-size: 15px; font-weight: 650; color: #3b3f52; }
.card-title .el-icon { color: #6366f1; }
.count-chip {
  background: linear-gradient(135deg, #6366f1, #06b6d4); color: #fff;
  font-size: 11.5px; padding: 1px 9px; border-radius: 999px; font-weight: 600;
}
.mono { font-family: ui-monospace, "SF Mono", Consolas, monospace; color: #6366f1; }
.endpoint-desc { font-size: 12px; color: #8a90a5; margin-top: 3px; }
.endpoint-meta { font-size: 12px; color: #6b7186; }
.key-title { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.key-prefix { font-family: ui-monospace, "SF Mono", Consolas, monospace; color: #6366f1; font-size: 12px; }
.key-name { color: #3b3f52; font-size: 12.5px; }
.duration { font-family: ui-monospace, "SF Mono", Consolas, monospace; color: #4338ca; }
.pager { display: flex; justify-content: flex-end; margin-top: 16px; }
.empty { padding: 30px 0; text-align: center; color: #98a0b3; font-size: 13px; }
</style>
