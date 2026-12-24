<template>
  <div class="case-page">
    <!-- 左栏：项目 + 用例列表 -->
    <div class="left panel">
      <div class="left-head">
        <el-select :model-value="projectId" placeholder="选择项目" style="width: 100%" :disabled="caseBusy"
          @update:model-value="chooseProject">
          <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
        </el-select>
        <div class="left-ops">
          <el-button size="small" type="primary" plain :icon="Plus" :disabled="!projectId || caseBusy" @click="newCase">新建</el-button>
          <el-dropdown trigger="click" :disabled="!projectId || caseBusy" @command="openImport">
            <el-button size="small" :disabled="!projectId || caseBusy">
              导入 <el-icon class="el-icon--right"><ArrowDown /></el-icon>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="curl">cURL 请求</el-dropdown-item>
                <el-dropdown-item command="openapi">OpenAPI 文档</el-dropdown-item>
                <el-dropdown-item command="file">用例文件（JSON / CSV / Markdown）</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
        <div class="left-ops">
          <el-button size="small" :icon="VideoPlay" title="执行本项目全部启用用例"
            :disabled="!projectId || caseBusy || batchActive || environmentUnavailable"
            @click="openAllRun">
            执行全部
          </el-button>
          <el-button v-if="batchRun" size="small" link type="primary" @click="runAllVisible = true">
            最近批次
          </el-button>
          <el-dropdown trigger="click" :disabled="!projectId || caseBusy" @command="onBulkCommand">
            <el-button size="small" :disabled="!projectId || caseBusy">
              批量管理 <el-icon class="el-icon--right"><ArrowDown /></el-icon>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="select">{{ selecting ? '退出选择' : '选择用例' }}</el-dropdown-item>
                <el-dropdown-item command="history">项目执行历史</el-dropdown-item>
                <el-dropdown-item command="enable" divided>启用整个项目的停用用例</el-dropdown-item>
                <el-dropdown-item command="disable">停用整个项目的用例</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
        <div class="case-filters">
          <el-input v-model="caseKeyword" placeholder="名称或请求路径" size="small" clearable
            :disabled="bulkSaving" @input="searchCases" />
          <el-select v-model="caseStatus" size="small" aria-label="用例状态" :disabled="bulkSaving" @change="searchCases">
            <el-option label="全部" value="all" />
            <el-option label="已启用" value="enabled" />
            <el-option label="已停用" value="disabled" />
          </el-select>
        </div>
        <template v-if="selecting">
          <div class="selection-summary">
            <el-checkbox :model-value="allVisibleSelected" :indeterminate="someVisibleSelected"
              :disabled="selectionUnavailable || !cases.length" @change="checked => selectForBulk(cases, checked)">全选本页</el-checkbox>
            <span>已选 {{ selectedCaseIds.length }} 条</span>
            <el-button link size="small" :disabled="selectionUnavailable || !selectedCaseIds.length" @click="clearSelection">清空</el-button>
            <el-button link size="small" :disabled="selectionUnavailable || !caseTotal || caseTotal > maxBulkCases"
              @click="selectFiltered">选择全部筛选结果</el-button>
          </div>
          <div class="left-ops">
            <el-button size="small" type="primary" plain :disabled="selectedRunUnavailable"
              @click="openSelectedRun">执行所选</el-button>
            <el-button size="small" :disabled="bulkSelectionUnavailable"
              @click="saveEnabled(true, true)">启用所选</el-button>
            <el-button size="small" :disabled="bulkSelectionUnavailable"
              @click="saveEnabled(false, true)">停用所选</el-button>
            <el-button size="small" :disabled="bulkSelectionUnavailable" @click="exportSelected">导出所选</el-button>
            <el-button size="small" type="danger" plain :disabled="bulkSelectionUnavailable" @click="deleteSelected">删除所选</el-button>
          </div>
          <small v-if="selectionOverLimit" class="selection-limit">一次最多处理 {{ maxBulkCases }} 条，请缩小筛选范围。</small>
          <small v-else-if="selectionHasDisabled" class="selection-limit">所选含停用用例，启用或取消勾选后可执行。</small>
        </template>
      </div>
      <div class="case-list" v-loading="listLoading">
        <el-alert v-if="listError" title="用例加载失败" type="error" :closable="false">
          <el-button link type="primary" @click="loadCases">重试</el-button>
        </el-alert>
        <div
          v-for="c in cases"
          :key="c.id"
          class="case-item"
          :class="{ active: currentCase?.id === c.id }"
        >
          <el-checkbox v-if="selecting" :model-value="selectedCaseIds.includes(c.id)" :aria-label="`选择 ${c.name}`"
            :disabled="selectionUnavailable" @change="checked => selectForBulk([c], checked)" />
          <button type="button" class="case-link" :disabled="caseBusy"
            :aria-current="currentCase?.id === c.id ? 'true' : undefined" @click="selectCase(c.id)">
            <el-tag size="small" :type="methodColor(c.method)">{{ c.method }}</el-tag>
            <span class="case-label">
              <span class="c-name" :title="c.name">{{ c.name }}</span>
              <span class="case-path" :title="c.url">{{ c.url }}</span>
            </span>
            <el-tag v-if="!c.enabled" size="small" type="info">停用</el-tag>
          </button>
        </div>
        <el-empty v-if="projectId && !listLoading && !listError && !cases.length"
          :description="caseKeyword.trim() || caseStatus !== 'all' ? '没有符合条件的用例' : '暂无用例'" :image-size="60" />
        <el-empty v-if="!projectId" description="请选择项目后查看用例" :image-size="60" />
      </div>
      <el-pagination v-if="projectId && caseTotal" class="case-pagination" small
        :current-page="casePage" :page-size="casePageSize" :total="caseTotal" :pager-count="5"
        layout="total, prev, pager, next" :disabled="selectionUnavailable" @current-change="changeCasePage" />
    </div>

    <!-- 右栏：编辑器 + 结果 -->
    <div class="right panel">
      <div v-if="selectedProject" class="execution-context">
        <strong>{{ selectedProject.name }}</strong>
        <environment-select v-model="environmentId" :environments="environments" :loading="environmentLoading"
          :disabled="caseBusy || environmentFailed" class="target-select" />
        <span>Base URL · {{ selectedEnvironment?.base_url || selectedProject.base_url || '未配置' }}</span>
        <small v-if="environmentId">请使用相对请求路径。</small>
        <el-button v-if="environmentFailed" link type="primary" @click="reloadEnvironments">重试加载环境</el-button>
      </div>
      <template v-if="currentCase">
        <div class="case-actions">
          <el-button size="small" :loading="running === 'draft'" :disabled="caseBusy || environmentUnavailable"
            @click="run('draft')">试跑草稿</el-button>
          <el-button size="small" type="primary" :loading="running === 'saved'" :disabled="caseBusy || environmentUnavailable"
            @click="run('saved')">保存并执行</el-button>
          <el-button size="small" :loading="saving" :disabled="caseBusy" @click="saveCase">保存</el-button>
          <el-dropdown trigger="click" :disabled="caseBusy" @command="expandScenarios">
            <el-button size="small" :disabled="caseBusy">扩展场景 <el-icon class="el-icon--right"><ArrowDown /></el-icon></el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="copy" :disabled="!currentCase.id">复制用例</el-dropdown-item>
                <el-dropdown-item command="data">数据驱动生成</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
          <el-button size="small" :disabled="caseBusy || !currentCase.id" @click="openHistory">历史</el-button>
          <el-tag v-if="isDirty" type="warning" size="small">有未保存修改</el-tag>
        </div>
        <el-form inline :disabled="caseBusy" class="case-editor" @submit.prevent>
          <!-- 请求行 -->
          <div class="req-line">
            <el-select v-model="currentCase.method" class="m-select">
              <el-option v-for="m in methods" :key="m" :label="m" :value="m" />
            </el-select>
            <el-input v-model="currentCase.url" placeholder="接口路径或完整 URL，支持 {{变量}}" class="url-input mono" />
          </div>

          <div class="meta-line">
            <el-form-item label="用例名">
              <el-input v-model="currentCase.name" style="width: 220px" />
            </el-form-item>
            <el-form-item label="超时(s)">
              <el-input-number v-model="currentCase.timeout_s" :min="1" :max="120" style="width: 110px" />
            </el-form-item>
            <el-form-item label="启用">
              <el-switch v-model="currentCase.enabled" />
            </el-form-item>
            <el-button link type="danger" size="small" class="del-case" @click="delCase">
              {{ currentCase.id ? '删除用例' : '放弃草稿' }}
            </el-button>
          </div>

          <!-- 请求 Tabs -->
          <el-tabs v-model="reqTab" class="editor-tabs">
            <el-tab-pane label="Params" name="params">
              <kv-editor v-model="currentCase.params" placeholder-key="参数名" placeholder-value="参数值" />
            </el-tab-pane>
            <el-tab-pane label="Headers" name="headers">
              <kv-editor v-model="currentCase.headers" placeholder-key="Header 名" placeholder-value="Header 值" />
            </el-tab-pane>
            <el-tab-pane label="Body" name="body">
              <el-radio-group v-model="currentCase.body_type" size="small">
                <el-radio-button value="none">无</el-radio-button>
                <el-radio-button value="json">JSON</el-radio-button>
                <el-radio-button value="raw">Raw</el-radio-button>
              </el-radio-group>
              <el-input
                v-if="currentCase.body_type !== 'none'"
                v-model="currentCase.body"
                type="textarea"
                :rows="8"
                class="body-input mono"
                :placeholder="currentCase.body_type === 'json' ? JSON_EXAMPLE_PLACEHOLDER : '原始文本'"
              />
            </el-tab-pane>
            <el-tab-pane name="asserts">
              <template #label>断言 ({{ currentCase.assertions.length }})</template>
              <div v-for="(a, i) in currentCase.assertions" :key="i" class="assert-row">
                <el-select v-model="a.type" size="small" style="width: 120px">
                  <el-option label="状态码" value="status_code" />
                  <el-option label="JSON 字段" value="json" />
                  <el-option label="JSON 结构" value="json_schema" />
                  <el-option label="响应头" value="header" />
                  <el-option label="响应正文" value="body" />
                  <el-option label="耗时(ms)" value="duration" />
                  <el-option label="提取变量" value="extract" />
                </el-select>
                <template v-if="a.type === 'extract'">
                  <el-input v-model="a.name" size="small" placeholder="变量名" style="width: 110px" class="mono" />
                  <el-select v-model="a.source" size="small" style="width: 95px">
                    <el-option label="JSON" value="json" />
                    <el-option label="Header" value="header" />
                    <el-option label="正文" value="body" />
                  </el-select>
                  <el-input
                    v-if="a.source !== 'body'"
                    v-model="a.path"
                    size="small"
                    :placeholder="a.source === 'json' ? '$.data.token' : 'header 名'"
                    style="width: 150px"
                    class="mono"
                  />
                </template>
                <template v-else-if="a.type === 'json_schema'">
                  <el-input :model-value="typeof a.value === 'string' ? a.value : JSON.stringify(a.value, null, 2)"
                    @update:model-value="value => a.value = value" type="textarea" :rows="4"
                    placeholder='{"type":"object","required":["id"],"properties":{"id":{"type":"integer"}}}'
                    aria-label="JSON Schema 契约" class="mono" style="flex: 1; min-width: min(100%, 260px)" />
                </template>
                <template v-else>
                  <el-input
                    v-if="['json', 'header'].includes(a.type)"
                    v-model="a.path"
                    size="small"
                    :placeholder="a.type === 'json' ? '$.data.id' : 'header 名'"
                    style="width: 170px"
                    class="mono"
                  />
                  <el-select v-model="a.op" size="small" style="width: 110px">
                    <el-option v-for="o in ops" :key="o.v" :label="o.l" :value="o.v" />
                  </el-select>
                  <el-select
                    v-if="!['exists', 'not_exists'].includes(a.op) && a.type === 'json' && (typeof a.value === 'boolean' || a.value === null)"
                    :model-value="JSON.stringify(a.value)"
                    size="small"
                    aria-label="布尔值或 null"
                    style="width: 150px"
                    @change="value => a.value = JSON.parse(value)"
                  >
                    <el-option label="true（布尔值）" value="true" />
                    <el-option label="false（布尔值）" value="false" />
                    <el-option label="null（空值）" value="null" />
                  </el-select>
                  <el-input
                    v-else-if="!['exists', 'not_exists'].includes(a.op)"
                    :model-value="typeof a.value === 'string' || typeof a.value === 'number' ? a.value : JSON.stringify(a.value)"
                    @update:model-value="value => a.value = value"
                    size="small"
                    placeholder="期望值"
                    style="width: 150px"
                    class="mono"
                  />
                </template>
                <el-input v-model="a.desc" size="small" placeholder="说明(可选)" style="width: 140px" />
                <el-button link type="danger" size="small" @click="currentCase.assertions.splice(i, 1)">删除</el-button>
              </div>
              <el-button size="small" :icon="Plus" plain @click="addAssert">添加断言</el-button>
            </el-tab-pane>
          </el-tabs>
        </el-form>

        <!-- 执行结果 -->
        <div v-if="result" class="result">
          <div class="result-head">
            <el-tag :type="statusType(result.status)" size="large">
              {{ resultStatus(result) }}
            </el-tag>
            <el-tag v-if="!result.record_id" type="info">草稿试跑 · 未写入历史</el-tag>
            <span class="r-item mono">HTTP {{ result.status_code ?? '-' }}</span>
            <span class="r-item mono">{{ result.duration_ms }} ms</span>
            <span v-if="result.response?.environment" class="r-item">
              执行环境 · {{ result.response.environment.name }}
            </span>
            <span class="r-item">{{ passedCount }}/{{ result.assertions.length }} 断言通过</span>
            <span v-if="result.error_message" class="r-err">{{ result.error_message }}</span>
            <el-button v-if="result.status_code != null" link type="primary" :disabled="caseBusy"
              @click="responseAssertionsVisible = true">从响应生成断言</el-button>
            <el-button v-if="isIssueResult(result)" link type="primary"
              @click="openFailureDraft(result, result.record_id)">缺陷草稿</el-button>
          </div>
          <el-tabs v-model="respTab">
            <el-tab-pane label="响应体" name="body">
              <pre class="resp-body mono">{{ prettyBody }}</pre>
            </el-tab-pane>
            <el-tab-pane :label="`断言 (${result.assertions.length})`" name="asserts">
              <div v-for="(a, i) in result.assertions" :key="i" class="assert-result">
                <el-tag size="small" :type="a.passed ? 'success' : 'danger'" class="a-badge">
                  {{ a.passed ? 'PASS' : 'FAIL' }}
                </el-tag>
                <span class="a-desc">{{ a.desc }}</span>
                <span class="a-msg">{{ a.message }}</span>
              </div>
              <el-empty v-if="!result.assertions.length" description="无用例断言" :image-size="50" />
            </el-tab-pane>
            <el-tab-pane :label="`提取变量 (${extractedCount})`" name="extracted">
              <div v-for="(val, key) in result.extracted || {}" :key="key" class="assert-result">
                <el-tag size="small" type="success" class="a-badge">变量</el-tag>
                <span class="mono var-key">{{ varToken(key) }}</span>
                <span class="a-msg mono">{{ val }}</span>
              </div>
              <el-empty v-if="!extractedCount" description="本用例未提取变量" :image-size="50" />
            </el-tab-pane>
            <el-tab-pane label="请求详情" name="req">
              <pre class="resp-body mono">{{ prettyRequest }}</pre>
            </el-tab-pane>
          </el-tabs>
        </div>
      </template>
      <el-empty v-else description="选择左侧用例开始编辑" />
    </div>

    <!-- 历史弹窗 -->
    <OpenApiImportDialog v-if="openApiVisible && selectedProject" :project-id="selectedProject.id"
      :project-name="selectedProject.name" @close="openApiVisible = false" @imported="onCasesImported" />
    <CaseFileImportDialog v-if="caseFileVisible && selectedProject" :project-id="selectedProject.id"
      :project-name="selectedProject.name" @close="caseFileVisible = false" @imported="onFileImported" />
    <CurlImportDialog v-if="curlVisible && selectedProject"
      :base-url="selectedEnvironment?.base_url || selectedProject.base_url || ''" :relative-required="Boolean(environmentId)"
      @close="curlVisible = false" @apply="applyCurlDraft" />
    <DataDrivenCasesDialog v-if="dataDrivenTemplate && selectedProject" :project-id="selectedProject.id"
      :project-name="selectedProject.name" :template="dataDrivenTemplate"
      @close="dataDrivenTemplate = null" @imported="onCasesImported" />

    <el-dialog v-model="historyVisible" :title="`执行历史 · ${historyTarget?.name || ''}`" width="min(860px, 96vw)">
      <div class="history-ops">
        <el-radio-group v-model="historyStatus" size="small" @change="loadHistory(1)">
          <el-radio-button value="">全部</el-radio-button>
          <el-radio-button value="success">通过</el-radio-button>
          <el-radio-button value="failed">断言失败</el-radio-button>
          <el-radio-button value="error">异常</el-radio-button>
        </el-radio-group>
      </div>
      <el-alert v-if="historyError" title="无法加载执行历史" type="error" :closable="false">
        <el-button link type="primary" @click="loadHistory(historyPage)">重试</el-button>
      </el-alert>
      <el-table v-loading="historyLoading" :data="records" size="small" empty-text="当前用例没有符合条件的执行记录" @row-click="showRecord">
        <el-table-column prop="case_name" label="用例" min-width="160" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="statusType(row.status)">
              {{ row.status === 'success' ? '通过' : row.status === 'failed' ? '失败' : '异常' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="status_code" label="状态码" width="70" />
        <el-table-column prop="duration_ms" label="耗时" width="80">
          <template #default="{ row }">{{ row.duration_ms }} ms</template>
        </el-table-column>
        <el-table-column prop="error_message" label="错误" min-width="120" show-overflow-tooltip />
        <el-table-column prop="created_at" label="时间" width="160" />
      </el-table>
      <el-pagination
        v-model:current-page="historyPage"
        :page-size="historySize"
        :total="historyTotal"
        layout="prev, pager, next"
        class="history-page"
        @current-change="loadHistory"
      />
    </el-dialog>

    <!-- 历史详情弹窗 -->
    <el-dialog v-model="recordVisible" :title="`执行详情 #${record?.id || ''}`" width="min(760px, 96vw)">
      <p v-if="record?.response?.environment">
        执行环境 {{ record.response.environment.name }} · {{ record.response.environment.base_url || '未配置 Base URL' }}
      </p>
      <template v-if="record">
        <div class="result-head" style="margin-bottom: 10px">
          <el-tag :type="statusType(record.status)">
            {{ resultStatus(record) }}
          </el-tag>
          <span class="r-item mono">HTTP {{ record.status_code ?? '-' }}</span>
          <span class="r-item mono">{{ record.duration_ms }} ms</span>
          <span class="r-item">{{ record.created_at }}</span>
          <el-button v-if="isIssueResult(record)" link type="primary"
            @click="openFailureDraft(record, record.id)">缺陷草稿</el-button>
        </div>
        <div v-for="(a, i) in record.assertions" :key="i" class="assert-result">
          <el-tag size="small" :type="a.passed ? 'success' : 'danger'" class="a-badge">
            {{ a.passed ? 'PASS' : 'FAIL' }}
          </el-tag>
          <span class="a-desc">{{ a.desc }}</span>
          <span class="a-msg">{{ a.message }}</span>
        </div>
        <div v-for="(val, key) in record.response?.extracted || {}" :key="key" class="assert-result">
          <el-tag size="small" type="success" class="a-badge">变量</el-tag>
          <span class="mono var-key">{{ varToken(key) }}</span>
          <span class="a-msg mono">{{ val }}</span>
        </div>
        <pre class="resp-body mono">{{ prettyRecordRequest }}</pre>
        <pre class="resp-body mono">{{ prettyRecordBody }}</pre>
      </template>
    </el-dialog>

    <el-dialog v-model="selectedRunVisible" :title="`${selectedRunScope === 'all' ? '执行全部' : '执行所选'} · ${selectedRunCases.length} 条用例`"
      width="min(920px, 96vw)" :close-on-click-modal="false" :close-on-press-escape="!runAllLoading"
      :show-close="!runAllLoading">
      <p class="selected-run-context">
        {{ [selectedProject?.name, selectedEnvironment?.name || '项目默认',
          selectedEnvironment?.base_url || selectedProject?.base_url].filter(Boolean).join(' · ') }}
      </p>
      <p class="poll-hint">如果用例依赖登录或准备数据，请选中前置用例并排在前面。</p>
      <div class="preflight-summary">
        <span v-if="planLoading">正在检查执行配置…</span>
        <el-alert v-else-if="planError" title="执行前检查未完成，请重试。" type="error" :closable="false" />
        <el-tag v-else-if="plan" :type="plan.issue_count ? 'warning' : 'success'">
          {{ plan.issue_count ? `发现 ${plan.issue_count} 项配置问题` : '配置检查通过' }}
        </el-tag>
        <span v-if="plan?.dependency_count">{{ plan.dependency_count }} 处依赖前序步骤的提取变量</span>
        <el-button link type="primary" :disabled="planLoading || runAllLoading" @click="checkRunPlan">重新检查</el-button>
      </div>
      <p v-if="plan" class="poll-hint">检查基于已保存配置，提取变量的实际值及服务响应将在执行时验证。</p>
      <el-alert v-if="isDirty && selectedRunCases.some(c => c.id === currentCase?.id)"
        class="selected-run-note" title="当前编辑有未保存的修改，本批次使用已保存的用例内容。"
        type="info" :closable="false" />
      <el-table v-loading="planLoading" :data="selectedRunCases" size="small" max-height="360" row-key="id">
        <el-table-column type="index" label="顺序" width="58" />
        <el-table-column prop="method" label="方法" width="78" />
        <el-table-column prop="name" label="用例" min-width="130" show-overflow-tooltip />
        <el-table-column prop="url" label="请求路径" min-width="140" show-overflow-tooltip />
        <el-table-column label="执行前检查" min-width="230">
          <template #default="{ row }">
            <div v-for="issue in planStep(row.id)?.issues || []" :key="issue" class="preflight-issue">{{ issue }}</div>
            <div v-for="dependency in planStep(row.id)?.dependencies || []" :key="dependency.variable" class="preflight-dependency">
              {{ dependency.variable }} · 由第 {{ dependency.position }} 步提取
            </div>
            <span v-if="planStep(row.id) && !planStep(row.id).issues.length && !planStep(row.id).dependencies.length">通过</span>
          </template>
        </el-table-column>
        <el-table-column v-if="selectedRunScope === 'selected'" label="调整顺序" width="120">
          <template #default="{ $index, row }">
            <el-button link type="primary" :aria-label="`上移 ${row.name}`" :disabled="runAllLoading || planLoading || $index === 0"
              @click="moveSelectedCase($index, -1)">上移</el-button>
            <el-button link type="primary" :aria-label="`下移 ${row.name}`"
              :disabled="runAllLoading || planLoading || $index === selectedRunCases.length - 1"
              @click="moveSelectedCase($index, 1)">下移</el-button>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button :disabled="runAllLoading" @click="selectedRunVisible = false">取消</el-button>
        <el-button type="primary" :disabled="planSubmitUnavailable" :loading="runAllLoading"
          @click="submitSelectedRun">提交执行</el-button>
      </template>
    </el-dialog>

    <!-- 批量执行弹窗：执行中显示进度，完成后显示结果 -->
    <el-dialog v-model="runAllVisible" :title="batchRun?.name || '批量执行'" width="min(860px, 96vw)">
      <p v-if="batchTarget" class="poll-hint">{{ batchTarget }}</p>
      <el-alert v-if="pollFailed" title="暂时无法获取批次结果" type="error" :closable="false">
        <el-button link type="primary" @click="startPolling(batchRun.id)">重新获取</el-button>
      </el-alert>
      <template v-if="batchRun && !runFinished">
        <div class="progress-line">
          <el-tag :type="batchRun.status === 'error' ? 'danger' : 'primary'">{{ statusLabel(batchRun.status) }}</el-tag>
          <el-progress
            :percentage="runPercent"
            :status="batchRun.status === 'error' ? 'exception' : undefined"
            class="progress-bar"
          />
          <span class="r-item mono">{{ batchRun.done }}/{{ batchRun.total }}</span>
        </div>
        <p class="poll-hint">任务已提交后台 Worker 执行，本弹窗每秒自动刷新进度，可关闭继续其他操作。</p>
      </template>
      <template v-else-if="batchRun">
        <div v-if="batchRun.status === 'error'" class="r-err" style="margin-bottom: 10px">{{ batchRun.error_message }}</div>
        <div class="result-head" style="margin-bottom: 10px">
          <el-tag :type="statusType(batchRun.status)">
            {{ batchRun.status === 'success' ? '全部通过' : batchRun.status === 'failed' ? '存在失败' : '任务异常' }}
          </el-tag>
          <el-tag type="info">共 {{ batchRun.total }}</el-tag>
          <el-tag type="success">通过 {{ batchRun.success }}</el-tag>
          <el-tag type="danger">失败 {{ batchRun.failed }}</el-tag>
          <el-tag type="warning">异常 {{ batchRun.error }}</el-tag>
          <el-tag>通过率 {{ batchRun.pass_rate }}%</el-tag>
          <el-button link type="primary" @click="$router.push({ path: '/reports', query: { run_id: batchRun.id } })">
            查看报告
          </el-button>
        </div>
        <el-table :data="runAllResults" size="small">
          <el-table-column prop="case_name" label="用例" min-width="160" />
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)">
                {{ row.status === 'success' ? '通过' : row.status === 'failed' ? '失败' : '异常' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="duration_ms" label="耗时" width="80">
            <template #default="{ row }">{{ row.duration_ms }} ms</template>
          </el-table-column>
          <el-table-column label="提取变量" min-width="150" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="mono">{{ Object.entries(row.extracted || {}).map(([k, v]) => `${k}=${v}`).join(', ') || '-' }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="error_message" label="错误" min-width="140" show-overflow-tooltip />
          <el-table-column label="操作" width="90">
            <template #default="{ row }">
              <el-button v-if="row.case_id" link type="primary" :disabled="caseBusy"
                @click="openBatchCase(row.case_id)">打开用例</el-button>
            </template>
          </el-table-column>
        </el-table>
      </template>
    </el-dialog>
    <FailureDraftDialog v-if="failureDraft" :source="failureDraft" @close="failureDraft = null" />
    <ResponseAssertionsDialog v-if="responseAssertionsVisible && result && currentCase"
      :result="result" :assertions="currentCase.assertions"
      @close="responseAssertionsVisible = false" @apply="addResponseAssertions" />
  </div>
</template>

<script setup>
import { computed, h, nextTick, onMounted, onUnmounted, ref, resolveComponent, watch } from 'vue'
import { onBeforeRouteLeave, useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowDown, Plus, VideoPlay } from '@element-plus/icons-vue'
import {
  apiBulkDisableCases, apiBulkEnableCases, apiCasePage, apiCreateCase, apiDeleteCase, apiProjects,
  apiCaseDetail, apiDebugRun, apiDuplicateCase, apiRecordDetail, apiRecords, apiRunCase, apiSetSelectedCasesEnabled, apiUpdateCase,
  apiDeleteSelectedCases, apiExportCases,
} from '@/api/case'
import {
  apiBatchRun, apiBatchRunDetail, apiCheckExecution, apiRunAllAsync, apiRunSelectedAsync,
} from '@/api/task'
import { isIssueResult, resultStatus } from '@/utils/failureDraft'
import { formatResponseBody, newAssertions } from '@/utils/responseAssertions'
import CurlImportDialog from './CurlImportDialog.vue'
import EnvironmentSelect from './EnvironmentSelect.vue'
import FailureDraftDialog from './FailureDraftDialog.vue'
import ResponseAssertionsDialog from './ResponseAssertionsDialog.vue'
import OpenApiImportDialog from './OpenApiImportDialog.vue'
import CaseFileImportDialog from './CaseFileImportDialog.vue'
import DataDrivenCasesDialog from './DataDrivenCasesDialog.vue'
import { useEnvironments } from './useEnvironments'

const route = useRoute()
const methods = ['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS']
const JSON_EXAMPLE_PLACEHOLDER = '{"key": "value"}，支持 {{变量}}'
const ops = [
  { v: 'eq', l: '等于' }, { v: 'ne', l: '不等于' },
  { v: 'gt', l: '大于' }, { v: 'ge', l: '大于等于' },
  { v: 'lt', l: '小于' }, { v: 'le', l: '小于等于' },
  { v: 'contains', l: '包含' }, { v: 'not_contains', l: '不包含' },
  { v: 'startswith', l: '前缀' }, { v: 'endswith', l: '后缀' },
  { v: 'regex', l: '正则' }, { v: 'exists', l: '存在' }, { v: 'not_exists', l: '不存在' },
]

/** KV 编辑器（Params / Headers 共用），注册为局部组件。
 *
 * 注意：编辑中的「空 key 行」必须保留在本地行列表里，
 * 只在 emit 给父组件的 dict 中过滤掉 —— 否则「添加」按钮加出来的
 * 空行会被立即丢弃，表现为点击没反应。
 */
const KvEditor = {
  props: { modelValue: { type: Object, default: () => ({}) }, placeholderKey: String, placeholderValue: String },
  emits: ['update:modelValue'],
  setup(props, { emit }) {
    const rows = ref(Object.entries(props.modelValue || {}).map(([k, v]) => ({ k, v })))
    let selfEmit = false
    // 外部整体替换 modelValue（切换用例/新建）时同步本地行；自己 emit 的变更不回灌
    watch(() => props.modelValue, (v) => {
      if (selfEmit) return
      const incoming = Object.entries(v || {}).map(([k, val]) => ({ k, v: val }))
      const same = incoming.length === rows.value.length
        && incoming.every((r, i) => r.k === rows.value[i].k && r.v === rows.value[i].v)
      if (!same) rows.value = incoming
    })
    const emitOut = () => {
      const out = {}
      for (const r of rows.value) if (r.k && r.k.trim()) out[r.k.trim()] = r.v
      selfEmit = true
      emit('update:modelValue', out)
      nextTick(() => { selfEmit = false })
    }
    return () =>
      h('div', { class: 'kv-editor' }, [
        ...rows.value.map((r, i) =>
          h('div', { class: 'kv-row', key: i }, [
            h(resolveComponent('el-input'), {
              modelValue: r.k, size: 'small', placeholder: props.placeholderKey, class: 'mono',
              'onUpdate:modelValue': (val) => { rows.value[i].k = val; emitOut() },
            }),
            h(resolveComponent('el-input'), {
              modelValue: r.v, size: 'small', placeholder: props.placeholderValue, class: 'mono',
              'onUpdate:modelValue': (val) => { rows.value[i].v = val; emitOut() },
            }),
            h(resolveComponent('el-button'), {
              link: true, type: 'danger', size: 'small',
              onClick: () => { rows.value.splice(i, 1); emitOut() },
            }, () => '删除'),
          ]),
        ),
        h(resolveComponent('el-button'), {
          size: 'small', plain: true, icon: Plus,
          onClick: () => rows.value.push({ k: '', v: '' }),
        }, () => '添加'),
      ])
  },
}

// ---- 状态 ----
const projects = ref([])
const projectId = ref(null)
const openApiVisible = ref(false)
const caseFileVisible = ref(false)
const curlVisible = ref(false)
const dataDrivenTemplate = ref(null)
const environmentId = ref(0)
const { environments, loading: environmentLoading, failed: environmentFailed,
  reload: reloadEnvironments } = useEnvironments(projectId)
const selectedEnvironment = computed(() => environments.value.find(item => item.id === environmentId.value))
const environmentUnavailable = computed(() =>
  environmentLoading.value || environmentFailed.value || Boolean(environmentId.value && !selectedEnvironment.value))
watch(projectId, () => { environmentId.value = 0 }, { flush: 'sync' })
const cases = ref([])
const listLoading = ref(false)
const listError = ref(false)
const selectedProject = computed(() => projects.value.find(project => project.id === projectId.value))
let listRequest = 0
const caseKeyword = ref('')
const caseStatus = ref('all')
const casePage = ref(1)
const casePageSize = 30
const caseTotal = ref(0)
const selecting = ref(false)
const selectedCases = ref([])
const selectedCaseIds = computed(() => selectedCases.value.map(c => c.id))
const maxBulkCases = 500
const bulkSaving = ref(false)
const allVisibleSelected = computed(() => cases.value.length > 0
  && cases.value.every(c => selectedCaseIds.value.includes(c.id)))
const someVisibleSelected = computed(() => cases.value.some(c => selectedCaseIds.value.includes(c.id))
  && !allVisibleSelected.value)
const selectionOverLimit = computed(() => selectedCaseIds.value.length > maxBulkCases)
const selectionHasDisabled = computed(() => selectedCases.value.some(c => !c.enabled))
const selectedRunCases = ref([])
const selectedRunVisible = ref(false)
const selectedRunScope = ref('selected')
const plan = ref(null)
const planLoading = ref(false)
const planError = ref(false)
let planRequest = 0
const currentCase = ref(null)
const savedPayload = ref(null)
const isDirty = computed(() => Boolean(currentCase.value
  && JSON.stringify(payload(currentCase.value)) !== JSON.stringify(savedPayload.value)))
const confirmingDiscard = ref(false)
const openingCase = ref(false)
const reqTab = ref('params')
const respTab = ref('body')
const saving = ref(false)
const running = ref('')
const result = ref(null)
const failureDraft = ref(null)
const responseAssertionsVisible = ref(false)

const historyVisible = ref(false)
const historyTarget = ref(null)
const historyStatus = ref('')
const historyPage = ref(1)
const historySize = 15
const historyTotal = ref(0)
const historyLoading = ref(false)
const historyError = ref(false)
const records = ref([])
const recordVisible = ref(false)
const record = ref(null)
let historyRequest = 0
let recordRequest = 0

const runAllVisible = ref(false)
const runAllLoading = ref(false)
const caseBusy = computed(() => Boolean(running.value) || saving.value || bulkSaving.value || runAllLoading.value
  || confirmingDiscard.value || openingCase.value || caseFileVisible.value)
const selectionUnavailable = computed(() => caseBusy.value || listLoading.value || listError.value)
const bulkSelectionUnavailable = computed(() =>
  selectionUnavailable.value || !selectedCaseIds.value.length || selectionOverLimit.value)
const batchRun = ref(null) // 当前批量任务：进度/汇总一体
const runAllResults = ref([])
const batchTarget = ref('')
const pollFailed = ref(false)
const batchActive = computed(() => Boolean(batchRun.value && !runFinished.value))
const selectedRunUnavailable = computed(() =>
  bulkSelectionUnavailable.value || selectionHasDisabled.value || batchActive.value || environmentUnavailable.value)
const planSubmitUnavailable = computed(() => !plan.value || planLoading.value || planError.value
  || caseBusy.value || batchActive.value || environmentUnavailable.value
  || (selectedRunScope.value === 'selected' && bulkSelectionUnavailable.value))
const planSteps = computed(() => new Map((plan.value?.steps || []).map(step => [step.id, step])))
const planStep = (id) => planSteps.value.get(id)

const runFinished = computed(() => batchRun.value && ['success', 'failed', 'error'].includes(batchRun.value.status))
const runPercent = computed(() => {
  const r = batchRun.value
  if (!r || !r.total) return 0
  return Math.round((r.done / r.total) * 100)
})
const statusLabel = (s) =>
  ({ pending: '排队中', running: '执行中', success: '通过', failed: '失败', error: '异常' }[s] || s)

const passedCount = computed(() => result.value?.assertions.filter((a) => a.passed).length ?? 0)
const extractedCount = computed(() => Object.keys(result.value?.extracted || {}).length)
const varToken = (key) => '{' + '{' + key + '}' + '}'
const prettyBody = computed(() => formatResponseBody(result.value?.response))
const prettyRequest = computed(() => JSON.stringify(result.value?.request || {}, null, 2))
const prettyRecordRequest = computed(() => JSON.stringify(record.value?.request || {}, null, 2))
const prettyRecordBody = computed(() => formatResponseBody(record.value?.response))

// ---- 数据加载 ----
async function loadProjects() {
  try { projects.value = await apiProjects() }
  catch { return }
  const qid = Number(route.query.project_id)
  // 默认选中第一个项目，避免界面空旷；带 project_id 查询参数时优先
  projectId.value = projects.value.some((p) => p.id === qid)
    ? qid
    : (projects.value[0]?.id ?? null)
  const caseId = Number(route.query.case_id)
  if (Number.isSafeInteger(caseId) && caseId > 0 && await openBatchCase(caseId)) return
  if (projectId.value) loadCases()
}

function clearSelection() {
  selectedCases.value = []
}

function searchCases() {
  clearSelection()
  casePage.value = 1
  loadCases()
}

function changeCasePage(page) {
  casePage.value = page
  loadCases()
}

function selectForBulk(items, checked) {
  const ids = new Set(items.map(c => c.id))
  selectedCases.value = checked
    ? [...new Map([...selectedCases.value, ...items].map(c => [c.id, c])).values()]
    : selectedCases.value.filter(c => !ids.has(c.id))
}

function openSelectedRun() {
  if (!projectId.value || selectedRunUnavailable.value) return
  selectedRunCases.value = [...selectedCases.value]
  selectedRunScope.value = 'selected'
  selectedRunVisible.value = true
  checkRunPlan()
}

function openAllRun() {
  if (!projectId.value || caseBusy.value || batchActive.value || environmentUnavailable.value) return
  selectedRunCases.value = []
  selectedRunScope.value = 'all'
  selectedRunVisible.value = true
  checkRunPlan()
}

async function checkRunPlan() {
  const generation = ++planRequest
  const pid = projectId.value
  const ids = selectedRunScope.value === 'selected' ? selectedRunCases.value.map(c => c.id) : null
  plan.value = null
  planError.value = false
  planLoading.value = true
  try {
    const result = await apiCheckExecution(pid, ids, environmentId.value)
    if (generation !== planRequest || !selectedRunVisible.value || projectId.value !== pid) return
    plan.value = result
    selectedRunCases.value = result.steps
  } catch {
    if (generation === planRequest) planError.value = true
  } finally {
    if (generation === planRequest) planLoading.value = false
  }
}

function moveSelectedCase(index, offset) {
  const rows = selectedRunCases.value
  const nextIndex = index + offset
  if (runAllLoading.value || planLoading.value || nextIndex < 0 || nextIndex >= rows.length) return
  const [moved] = rows.splice(index, 1)
  rows.splice(nextIndex, 0, moved)
  checkRunPlan()
}

function submitSelectedRun() {
  if (!selectedRunVisible.value || planSubmitUnavailable.value || !selectedRunCases.value.length) return
  return runBatch(selectedRunScope.value === 'all' ? undefined : selectedRunCases.value.map(c => c.id))
}

watch(environmentId, () => {
  if (selectedRunVisible.value) checkRunPlan()
})
watch(selectedRunVisible, (visible) => {
  if (!visible) {
    planRequest++
    plan.value = null
    planLoading.value = false
  }
})

function onBulkCommand(command) {
  if (command === 'history') {
    if (!caseBusy.value && projectId.value) showHistory({ projectId: projectId.value, name: selectedProject.value.name })
    return
  }
  if (command === 'select') {
    selecting.value = !selecting.value
    clearSelection()
    return
  }
  saveEnabled(command === 'enable', false)
}

async function saveEnabled(enabled, selectedOnly) {
  const pid = projectId.value
  if (!pid || caseBusy.value || (selectedOnly && bulkSelectionUnavailable.value)) return
  const ids = [...selectedCaseIds.value]
  const action = enabled ? '启用' : '停用'
  bulkSaving.value = true
  try {
    if (!selectedOnly) {
      await ElMessageBox.confirm(
        `确定${action}「${selectedProject.value?.name}」的全部用例？搜索和状态筛选只影响列表展示。`,
        `批量${action}`, { type: 'warning' },
      )
    }
    let changed
    let unchanged = 0
    if (selectedOnly) {
      ({ changed, unchanged } = await apiSetSelectedCasesEnabled(pid, ids, enabled))
    } else if (enabled) {
      changed = (await apiBulkEnableCases(pid)).enabled
    } else {
      changed = (await apiBulkDisableCases(pid)).disabled
    }
    const message = changed ? `已${action} ${changed} 条用例` : '用例已处于目标状态'
    ElMessage.success(unchanged && changed ? `${message}，${unchanged} 条状态相同` : message)
    if (currentCase.value?.id && (!selectedOnly || ids.includes(currentCase.value.id))) {
      currentCase.value.enabled = enabled
      savedPayload.value.enabled = enabled
    }
    clearSelection()
    await loadCases()
  } catch (err) {
    if (err?.response?.status === 409) await loadCases()
  } finally {
    bulkSaving.value = false
  }
}

async function chooseProject(id) {
  if (id === projectId.value || caseBusy.value || !await confirmDiscard()) return
  projectId.value = id
  resetProject()
}

function resetProject() {
  caseFileVisible.value = false
  openApiVisible.value = false
  curlVisible.value = false
  dataDrivenTemplate.value = null
  selectedRunVisible.value = false
  selecting.value = false
  clearSelection()
  caseKeyword.value = ''
  caseStatus.value = 'all'
  setEditor(null)
  cases.value = []
  casePage.value = 1
  caseTotal.value = 0
  loadCases()
}

function onCasesImported() {
  openApiVisible.value = false
  dataDrivenTemplate.value = null
  caseKeyword.value = ''
  caseStatus.value = 'disabled'
  searchCases()
}

function onFileImported() {
  caseFileVisible.value = false
  setEditor(null)
  clearSelection()
  onCasesImported()
}

async function selectFiltered() {
  if (selectionUnavailable.value || caseTotal.value > maxBulkCases) return
  bulkSaving.value = true
  try {
    const items = []
    for (let page = 1; page <= 5; page++) {
      const data = await apiCasePage(projectId.value, { page, page_size: 100, keyword: caseKeyword.value,
        enabled: caseStatus.value === 'all' ? undefined : caseStatus.value === 'enabled' })
      if (data.total > maxBulkCases) return ElMessage.warning('筛选结果超过 500 条，请缩小范围')
      items.push(...data.items)
      if (items.length >= data.total) break
    }
    selectedCases.value = [...new Map(items.map(item => [item.id, item])).values()]
  } catch { /* 请求层提示；保留原选择 */
  } finally { bulkSaving.value = false }
}

async function exportSelected() {
  if (bulkSelectionUnavailable.value) return
  bulkSaving.value = true
  try {
    const data = await apiExportCases(projectId.value, [...selectedCaseIds.value])
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
    const link = document.createElement('a')
    link.href = url; link.download = 'test-cases.json'; link.click(); URL.revokeObjectURL(url)
    ElMessage.success('已导出；文件含请求配置，请妥善保管凭证')
  } catch { /* 请求层提示 */ }
  finally { bulkSaving.value = false }
}

async function deleteSelected() {
  if (bulkSelectionUnavailable.value) return
  const ids = [...selectedCaseIds.value]
  bulkSaving.value = true
  try {
    await ElMessageBox.confirm(`删除「${selectedProject.value.name}」所选 ${ids.length} 条用例？历史记录和报告保留，已提交批次不会撤销。` +
      (ids.includes(currentCase.value?.id) && isDirty.value ? ' 当前用例未保存的修改将丢弃。' : ''), '批量删除用例', { type: 'warning' })
    const result = await apiDeleteSelectedCases(projectId.value, ids)
    if (ids.includes(currentCase.value?.id)) setEditor(null)
    clearSelection()
    ElMessage.success(`已删除 ${result.deleted} 条用例`)
    await loadCases()
  } catch { /* 取消或请求层提示，失败时保留选择 */ }
  finally { bulkSaving.value = false }
}

function expandScenarios(kind) {
  if (caseBusy.value || !currentCase.value) return
  if (kind === 'copy') {
    duplicateCase()
  } else if (kind === 'data' && validate()) {
    dataDrivenTemplate.value = JSON.parse(JSON.stringify(payload(currentCase.value)))
  }
}

async function openImport(kind) {
  if (!projectId.value || caseBusy.value) return
  if (kind === 'file') {
    if (await confirmDiscard()) caseFileVisible.value = true
    return
  }
  if (kind === 'curl') curlVisible.value = true
  else if (kind === 'openapi') openApiVisible.value = true
}

async function applyCurlDraft(data) {
  if (!curlVisible.value || caseBusy.value || !await confirmDiscard()) return
  setEditor(newDraft({
    ...data, name: `${data.method} 请求草稿`, assertions: [], enabled: false,
  }))
  savedPayload.value = null
  reqTab.value = data.body_type === 'none' ? 'headers' : 'body'
  curlVisible.value = false
}

async function loadCases() {
  const requestId = ++listRequest
  if (!projectId.value) return
  listLoading.value = true
  listError.value = false
  try {
    const data = await apiCasePage(projectId.value, {
      keyword: caseKeyword.value, page: casePage.value, page_size: casePageSize,
      enabled: caseStatus.value === 'all' ? undefined : caseStatus.value === 'enabled',
    })
    if (requestId === listRequest) {
      caseTotal.value = data.total
      const lastPage = Math.max(1, Math.ceil(data.total / casePageSize))
      if (casePage.value > lastPage) {
        casePage.value = lastPage
        return loadCases()
      }
      cases.value = data.items
      const latest = new Map(data.items.map(c => [c.id, c]))
      selectedCases.value = selectedCases.value.map(c => latest.get(c.id) || c)
    }
  } catch {
    if (requestId === listRequest) listError.value = true
  } finally {
    if (requestId === listRequest) listLoading.value = false
  }
}

async function selectCase(id) {
  if (id === currentCase.value?.id || caseBusy.value || !await confirmDiscard()) return
  const project = projectId.value
  openingCase.value = true
  try {
    const selected = await apiCaseDetail(id)
    if (projectId.value === project) setEditor(selected)
  } catch { /* 请求层已提示 */ }
  finally { openingCase.value = false }
}

async function openBatchCase(id) {
  if (caseBusy.value) return
  if (id === currentCase.value?.id) {
    runAllVisible.value = false
    return true
  }
  openingCase.value = true
  try {
    const selected = await apiCaseDetail(id)
    if (!await confirmDiscard()) return
    projectId.value = selected.project_id
    resetProject()
    setEditor(selected)
    runAllVisible.value = false
    return true
  } catch {
    /* 请求层已提示 */
  } finally {
    openingCase.value = false
  }
}

function setEditor(selected) {
  currentCase.value = selected ? JSON.parse(JSON.stringify(selected)) : null
  savedPayload.value = selected ? payload(selected) : null
  result.value = null
  responseAssertionsVisible.value = false
  reqTab.value = 'params'
}

async function confirmDiscard() {
  if (confirmingDiscard.value) return false
  if (!isDirty.value) return true
  confirmingDiscard.value = true
  try {
    await ElMessageBox.confirm('当前用例有未保存的修改，确定放弃这些修改？', '未保存的修改', {
      type: 'warning', confirmButtonText: '放弃修改', cancelButtonText: '继续编辑',
    })
    return true
  } catch {
    return false
  } finally {
    confirmingDiscard.value = false
  }
}

onBeforeRouteLeave((to) => {
  if (to.name === 'login') return true
  if (isDirty.value && (saving.value || running.value === 'saved')) {
    ElMessage.info('正在保存用例，请稍候')
    return false
  }
  return confirmDiscard()
})

function preventDraftLoss(event) {
  event.preventDefault()
  event.returnValue = ''
}

watch(isDirty, (dirty) => {
  if (dirty) window.addEventListener('beforeunload', preventDraftLoss)
  else window.removeEventListener('beforeunload', preventDraftLoss)
})
onUnmounted(() => window.removeEventListener('beforeunload', preventDraftLoss))

function newDraft(fields = {}) {
  return {
    id: null, name: '新用例', method: 'GET', url: '',
    headers: {}, params: {}, body_type: 'none', body: '',
    timeout_s: 10, assertions: [{ type: 'status_code', op: 'eq', value: '200', path: '', desc: '' }],
    enabled: true,
    ...fields,
  }
}

async function newCase() {
  if (caseBusy.value || !await confirmDiscard()) return
  setEditor(newDraft())
}

async function duplicateCase() {
  if (caseBusy.value || !currentCase.value?.id || !await confirmDiscard()) return
  const id = currentCase.value.id
  saving.value = true
  try {
    const copied = await apiDuplicateCase(id)
    caseKeyword.value = ''
    caseStatus.value = 'all'
    clearSelection()
    casePage.value = 1
    setEditor(copied)
    await loadCases()
    ElMessage.success('已复制为停用草稿，请修改场景和预期后启用')
  } catch {
    /* 请求层已提示 */
  } finally {
    saving.value = false
  }
}

function addAssert() {
  currentCase.value.assertions.push({ type: 'json', op: 'eq', value: '', path: '$', desc: '', name: '', source: 'json' })
}

function addResponseAssertions(proposed) {
  if (caseBusy.value || !currentCase.value || !responseAssertionsVisible.value) return
  const additions = newAssertions(currentCase.value.assertions, proposed)
  currentCase.value.assertions.push(...additions)
  if (additions.length) ElMessage.success(`已添加 ${additions.length} 条规则`)
  else ElMessage.info('所选规则已存在')
  reqTab.value = 'asserts'
  responseAssertionsVisible.value = false
}

function payload(c) {
  return {
    name: c.name?.trim() || '未命名用例',
    method: c.method, url: c.url?.trim(),
    headers: c.headers, params: c.params,
    body_type: c.body_type, body: c.body,
    timeout_s: c.timeout_s ?? 10, assertions: c.assertions, enabled: c.enabled,
  }
}

function validate() {
  if (!currentCase.value.url?.trim()) { ElMessage.warning('请填写请求 URL'); return false }
  if (currentCase.value.body_type === 'json' && currentCase.value.body.trim()) {
    try { JSON.parse(currentCase.value.body) }
    catch (e) { ElMessage.error('Body 不是合法 JSON：' + e.message); return false }
  }
  return true
}

async function persistCase() {
  const draft = currentCase.value
  const data = payload(draft)
  const saved = draft.id
    ? await apiUpdateCase(draft.id, data)
    : await apiCreateCase(projectId.value, data)
  currentCase.value = saved
  savedPayload.value = JSON.parse(JSON.stringify(payload(saved)))
  loadCases()
  return saved
}

async function saveCase() {
  if (caseBusy.value || !currentCase.value || !validate()) return
  saving.value = true
  try {
    await persistCase()
    ElMessage.success('已保存')
  } catch {
    /* 请求层已提示 */
  } finally {
    saving.value = false
  }
}

async function run(mode) {
  if (caseBusy.value || environmentUnavailable.value || !currentCase.value || !validate()) return
  running.value = mode
  respTab.value = 'body'
  result.value = null
  try {
    if (mode === 'draft') {
      const draft = currentCase.value
      const data = { ...payload(draft), project_id: projectId.value }
      const outcome = await apiDebugRun(data, environmentId.value)
      result.value = { ...outcome, case_id: draft.id, case_name: data.name }
    } else {
      const saved = currentCase.value.id && !isDirty.value ? currentCase.value : await persistCase()
      const outcome = await apiRunCase(saved.id, saved.timeout_s, environmentId.value)
      result.value = { ...outcome, case_id: saved.id }
    }
  } catch {
    /* 请求层已提示 */
  } finally {
    running.value = ''
  }
}

function openFailureDraft(result, recordId) {
  failureDraft.value = { projectName: selectedProject.value?.name, result, recordId }
}

async function runBatch(caseIds) {
  if (!projectId.value || caseBusy.value || batchActive.value || environmentUnavailable.value) return
  const target = selectedProject.value
  runAllLoading.value = true
  try {
    const d = caseIds
      ? await apiRunSelectedAsync(projectId.value, caseIds, environmentId.value)
      : await apiRunAllAsync(projectId.value, environmentId.value)
    selectedRunVisible.value = false
    batchTarget.value = [target?.name, d.environment?.name, d.environment?.base_url].filter(Boolean).join(' · ')
    batchRun.value = d
    runAllResults.value = []
    runAllVisible.value = true
    startPolling(d.id)
  } catch (err) {
    if (caseIds && err?.response?.status === 400) {
      selectedRunVisible.value = false
      await loadCases()
    }
  } finally {
    runAllLoading.value = false
  }
}

let pollTimer
let pollGeneration = 0
function startPolling(id) {
  stopPolling()
  const generation = pollGeneration
  pollFailed.value = false
  async function refresh() {
    try {
      const summary = await apiBatchRun(id)
      if (generation !== pollGeneration) return
      batchRun.value = summary
      if (!runFinished.value) {
        pollTimer = setTimeout(refresh, 1000)
        return
      }
      const detail = await apiBatchRunDetail(id)
      if (generation === pollGeneration) runAllResults.value = detail.results || []
    } catch {
      if (generation === pollGeneration) pollFailed.value = true
    }
  }
  refresh()
}
function stopPolling() {
  pollGeneration++
  clearTimeout(pollTimer)
}
onUnmounted(stopPolling)

function statusType(s) {
  return s === 'success' ? 'success' : s === 'failed' ? 'danger' : 'warning'
}
function methodColor(m) {
  return { GET: 'success', POST: 'primary', PUT: 'warning', DELETE: 'danger' }[m] || 'info'
}

// ---- 历史 ----
function openHistory() {
  if (caseBusy.value || !currentCase.value?.id) return
  showHistory({ projectId: projectId.value, caseId: currentCase.value.id, name: savedPayload.value.name })
}

function showHistory(target) {
  historyTarget.value = target
  historyStatus.value = ''
  historyTotal.value = 0
  historyVisible.value = true
  loadHistory()
}

async function loadHistory(page = 1) {
  if (!historyVisible.value || !historyTarget.value) return
  const generation = ++historyRequest
  const { projectId: pid, caseId } = historyTarget.value
  historyPage.value = page
  historyLoading.value = true
  historyError.value = false
  records.value = []
  try {
    const data = await apiRecords(pid, {
      page, page_size: historySize, case_id: caseId, status: historyStatus.value || undefined,
    })
    if (generation === historyRequest && historyVisible.value) {
      records.value = data.items
      historyTotal.value = data.total
    }
  } catch {
    if (generation === historyRequest && historyVisible.value) historyError.value = true
  } finally {
    if (generation === historyRequest) historyLoading.value = false
  }
}

async function showRecord(row) {
  const generation = ++recordRequest
  try {
    const detail = await apiRecordDetail(row.id)
    if (generation !== recordRequest || !historyVisible.value) return
    record.value = detail
    recordVisible.value = true
  } catch {
    /* 请求层已提示 */
  }
}

watch(historyVisible, (visible) => {
  if (!visible) recordRequest++
})

async function delCase() {
  if (caseBusy.value) return
  const c = currentCase.value
  if (!c?.id) {
    if (await confirmDiscard()) setEditor(null)
    return
  }
  saving.value = true
  try {
    await ElMessageBox.confirm(`确定删除用例「${c.name}」？历史执行记录和报告会保留。`, '删除用例', { type: 'warning' })
    await apiDeleteCase(c.id)
    selectedCases.value = selectedCases.value.filter(item => item.id !== c.id)
    setEditor(null)
    await loadCases()
    ElMessage.success('已删除')
  } catch {
    // 取消确认或请求层已提示错误
  } finally {
    saving.value = false
  }
}

onMounted(loadProjects)
</script>

<style scoped>
.case-page {
  display: flex;
  gap: 16px;
  height: calc(100vh - 94px);
}
.target-select { width: min(100%, 280px); }
.execution-context {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 12px;
  margin-bottom: 12px;
  padding: 9px 12px;
  border-radius: 8px;
  background: #edf4fc;
  color: #334960;
  overflow-wrap: anywhere;
}
.panel {
  background: #fff;
  border: 1px solid #e6e8ef;
  border-radius: 8px;
  overflow: auto;
}
.left {
  width: 280px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
}
.left-head {
  padding: 12px;
  border-bottom: 1px solid #eef0f5;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.left-ops {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.left-ops .el-button {
  flex: 1;
  margin-left: 0;
}
.case-filters {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 88px;
  gap: 8px;
}
.selection-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: #606266;
}
.selection-summary > span { white-space: nowrap; }
.selection-limit {
  color: #b66a10;
}
.case-list {
  flex: 1;
  overflow: auto;
  padding: 8px;
}
.case-pagination { padding: 8px 4px; justify-content: center; border-top: 1px solid #eef0f5; }
.case-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 0 5px;
  border-radius: 6px;
}
.case-item:hover {
  background: #f5f6fa;
}
.case-item.active {
  background: #eef0ff;
  color: #4f46e5;
}
.case-link {
  display: flex;
  align-items: center;
  flex: 1;
  min-width: 0;
  gap: 6px;
  padding: 8px 0;
  border: 0;
  background: transparent;
  color: inherit;
  text-align: left;
  cursor: pointer;
}
.case-link:disabled {
  cursor: default;
}
.case-label {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
  font-size: 13px;
}
.case-path {
  color: #606266;
  font-size: 11px;
}
.c-name, .case-path {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.right {
  flex: 1;
  min-width: 0;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.case-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.case-actions .el-button { margin-left: 0; }
.case-editor {
  display: grid;
  gap: 12px;
}
.req-line {
  display: flex;
  gap: 10px;
}
.m-select {
  width: 110px;
}
.url-input {
  flex: 1;
}
.meta-line {
  margin-bottom: 0;
}
.del-case {
  margin-left: auto;
}
.result {
  border-top: 1px dashed #dcdfe6;
  padding-top: 12px;
}
.result-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.r-item {
  font-size: 13px;
  color: #4b5268;
}
.r-err {
  font-size: 12px;
  color: #e6a23c;
}
.resp-body {
  max-height: 320px;
  overflow: auto;
  background: #f7f8fa;
  border-radius: 6px;
  padding: 10px;
  font-size: 12px;
  line-height: 1.5;
  margin: 0;
}
.assert-result {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px dashed #f0f1f5;
  font-size: 13px;
}
.a-badge {
  width: 48px;
  justify-content: center;
}
.a-desc {
  color: #16192b;
}
.a-msg {
  color: #6f7689;
  font-size: 12px;
}
.var-key {
  color: #4f46e5;
  font-weight: 600;
  font-size: 12px;
}
.mono {
  font-family: Consolas, Monaco, monospace;
}
.body-input {
  margin-top: 10px;
}
.progress-line {
  display: flex;
  align-items: center;
  gap: 12px;
}
.progress-bar {
  flex: 1;
}
.poll-hint {
  margin: 12px 0 0;
  font-size: 12px;
  color: #6f7689;
}
.selected-run-context {
  margin: 0;
  color: #334960;
  overflow-wrap: anywhere;
}
.selected-run-note { margin: 10px 0; }
.preflight-summary { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.preflight-issue { color: #a65d11; overflow-wrap: anywhere; }
.preflight-dependency { color: #606266; overflow-wrap: anywhere; }
.history-ops {
  margin-bottom: 10px;
}
.history-page {
  margin-top: 10px;
  justify-content: flex-end;
}
.kv-row {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
}
.assert-row {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
  flex-wrap: wrap;
}
@media (max-width: 760px) {
  .case-page { flex-direction: column; height: auto; }
  .left { width: auto; max-height: 340px; }
}
</style>
