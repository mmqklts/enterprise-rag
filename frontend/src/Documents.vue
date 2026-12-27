<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, computed } from "vue";
import { Upload, Trash2, FileText } from "lucide-vue-next";
import { api, DuplicateUpload, type Doc, type Job } from "./api";
const props = defineProps<{ base: string; editable: boolean }>();
const path = props.base + "/documents";
const docs = ref<Doc[]>([]),
  search = ref(""),
  exact = ref(false),
  error = ref(""),
  busy = ref(false);
const emit = defineEmits<{ submitting: [active: boolean] }>();
interface Entry {
  name: string;
  status: string;
  job?: Job;
  failed: boolean;
  skipped?: boolean;
  sameName?: boolean;
}
const batch = ref<Entry[]>([]);
const completed = computed(
  () => batch.value.filter((item) => item.status === "已入库").length,
);
const failed = computed(() => batch.value.filter((item) => item.failed).length);
const skipped = computed(
  () => batch.value.filter((item) => item.skipped).length,
);
const finished = computed(() => completed.value + failed.value + skipped.value);
const dateFormat = new Intl.DateTimeFormat("zh-CN", {
  dateStyle: "medium",
  timeStyle: "medium",
  timeZone: "Asia/Shanghai",
});
function fail(item: Entry, message: string) {
  item.status = message;
  item.failed = true;
}
const normalize = (s: string) => s.trim().normalize("NFC").toLowerCase();
const term = computed(() => normalize(search.value));
const matches = computed(() =>
  docs.value.filter((d) => normalize(d.filename) === term.value),
);
const visible = computed(() =>
  exact.value && term.value
    ? matches.value
    : docs.value.filter((d) => normalize(d.filename).includes(term.value)),
);
async function fingerprint(file: File) {
  if (!globalThis.crypto?.subtle) return;
  const digest = await crypto.subtle.digest(
    "SHA-256",
    await file.arrayBuffer(),
  );
  return Array.from(new Uint8Array(digest), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}
let active = true;
onBeforeUnmount(() => (active = false));
async function run(fn: () => Promise<void>) {
  busy.value = true;
  error.value = "";
  try {
    await fn();
    if (active) docs.value = await api<Doc[]>(path);
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
onMounted(() => run(async () => {}));
function upload(e: Event) {
  const input = e.target as HTMLInputElement;
  const files = Array.from(input.files ?? []);
  if (!files.length || busy.value || !props.editable) return;
  input.value = "";
  batch.value = files.map((file) => ({
    name: file.name,
    status: "等待上传",
    failed: false,
  }));
  run(async () => {
    emit("submitting", true);
    try {
      docs.value = await api<Doc[]>(path);
      const known = new Map(docs.value.map((d) => [d.document_id, d.filename]));
      const submitted = new Map<string, string>();
      const names = new Set(docs.value.map((d) => normalize(d.filename)));
      for (const [index, file] of files.entries()) {
        if (!active) return;
        const item = batch.value[index];
        if (!/\.(pdf|md|markdown|txt)$/i.test(file.name)) {
          fail(item, "不支持此格式");
          continue;
        }
        if (!file.size || file.size > 20 * 1024 * 1024) {
          fail(item, file.size ? "超过 20 MB" : "空文件");
          continue;
        }
        item.status = "正在查重";
        const hash = await fingerprint(file).catch(() => undefined);
        if (hash && (known.has(hash) || submitted.has(hash))) {
          item.skipped = true;
          item.status = known.has(hash)
            ? "已上传过，内容与「" + known.get(hash) + "」相同，已跳过"
            : "与本批「" + submitted.get(hash) + "」内容相同，已跳过";
          continue;
        }
        if (!active) return;
        const data = new FormData();
        data.append("knowledge_base_id", props.base.split("/").pop()!);
        data.append("file", file);
        item.status = "上传中";
        try {
          item.job = await api<Job>("/documents/upload", data);
          if (hash) submitted.set(hash, file.name);
          item.sameName = names.has(normalize(file.name));
          names.add(normalize(file.name));
          item.status = "已提交";
        } catch (e) {
          if (e instanceof DuplicateUpload) {
            item.skipped = true;
            item.status = e.message;
          } else fail(item, (e as Error).message);
        }
      }
    } finally {
      emit("submitting", false);
    }
    const deadline = Date.now() + 600000;
    while (active) {
      const pending = batch.value.filter(
        (item) => item.job && !item.failed && item.status !== "已入库",
      );
      if (!pending.length) return;
      if (Date.now() > deadline) {
        pending.forEach((item) => fail(item, "查询超时，请稍后刷新确认"));
        return;
      }
      let changed = false;
      for (const item of pending) {
        if (!active) return;
        try {
          const job = await api<Job>("/jobs/" + item.job!.id);
          if (job.status === "completed") {
            item.status = "已入库";
            changed = true;
          } else if (job.status === "failed")
            fail(item, job.error_message || "解析失败");
          else item.status = job.status === "pending" ? "排队中" : "解析中";
        } catch (e) {
          fail(item, "状态查询失败：" + (e as Error).message);
        }
      }
      if (finished.value === batch.value.length) return;
      if (active && changed) docs.value = await api<Doc[]>(path);
      await new Promise((resolve) => setTimeout(resolve, 2000));
    }
  });
}
function remove(d: Doc) {
  if (confirm("删除 " + d.filename + " 及其索引？已有会话仍保留引用快照。"))
    run(() =>
      api<void>(
        path + "/" + encodeURIComponent(d.document_id),
        undefined,
        "DELETE",
      ),
    );
}
</script>
<template>
  <section class="scroll docs">
    <h1>知识库文档 · {{ docs.length }}</h1>
    <div class="row">
      <input
        type="search"
        aria-label="搜索已入库文档"
        placeholder="搜索已入库文档的文件名"
        v-model="search"
      />
      <input
        hidden
        type="file"
        multiple
        ref="picker"
        accept=".pdf,.txt,.md,.markdown"
        @change="upload"
      />
      <button
        v-if="editable"
        class="primary"
        :disabled="busy"
        @click="($refs.picker as HTMLInputElement).click()"
      >
        <Upload />批量上传
      </button>
    </div>
    <div class="search-options row">
      <label
        ><input type="checkbox" v-model="exact" />仅完整同名（含扩展名）</label
      >
      <small v-if="term" aria-live="polite"
        >匹配 {{ visible.length }} 份 · 完整同名 {{ matches.length }} 份</small
      >
      <button type="button" :disabled="busy" @click="run(async () => {})">
        刷新
      </button>
    </div>
    <p>
      {{
        editable
          ? "可多选 PDF、Markdown、TXT，单个文件最大 20 MB。相同内容自动跳过，同名不同内容分别保留。"
          : "当前为只读模式"
      }}
    </p>
    <p v-if="error" class="error">{{ error }}</p>
    <section class="batch" v-if="batch.length">
      <div class="row">
        <strong aria-live="polite"
          >共 {{ batch.length }} 份 · 已入库 {{ completed }} · 跳过
          {{ skipped }} · 异常 {{ failed }}</strong
        ><button v-if="!busy" @click="batch = []">收起</button>
      </div>
      <progress :max="batch.length" :value="finished" />
      <div class="queue">
        <div class="row" v-for="(item, i) in batch" :key="i">
          <span :title="item.name">{{ item.name }}</span><small
            :class="{ bad: item.failed, skipped: item.skipped }"
            >{{ item.status
            }}{{
              item.sameName && item.status === "已入库"
                ? "（同名不同内容，已分别保留）"
                : ""
            }}</small
          >
        </div>
      </div>
    </section>
    <div v-if="visible.length" class="columns headings">
      <strong>文档名称</strong><strong>上传人</strong
      ><strong>上传时间（北京）</strong>
    </div>
    <div v-for="d in visible" :key="d.document_id" class="columns file">
      <div class="row">
        <FileText /><span :title="d.filename"
          >{{ d.filename
          }}<small
            >{{ d.chunking_strategy }} · {{ d.chunk_count }} 个分块</small
          ></span
        >
      </div>
      <span :title="d.uploaded_by">{{ d.uploaded_by }}</span>
      <time :datetime="d.uploaded_at || d.created_at"
        >{{ dateFormat.format(new Date(d.uploaded_at || d.created_at))
        }}<small v-if="!d.uploaded_at">入库时间</small></time
      >
      <button
        title="删除文档"
        :disabled="busy"
        v-if="editable"
        @click="remove(d)"
      >
        <Trash2 />
      </button>
    </div>
    <p v-if="!busy && !visible.length && !error">
      {{ search ? "没有匹配文件" : "暂无文档" }}
    </p>
  </section>
</template>
<style scoped>
.search-options {
  flex-wrap: wrap;
  margin-top: 8px;
  font-size: 14px;
}
.search-options label {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
}
.search-options button {
  margin-left: auto;
  padding: 4px 8px;
  color: #146858;
}
.skipped {
  color: #925600;
}
.batch {
  background: #f3f8f5;
  padding: 16px;
  border-radius: 12px;
  margin: 16px 0;
}
.batch strong {
  flex: 1;
}
.queue {
  max-height: 180px;
  overflow: auto;
}
.queue small {
  max-width: 60%;
  overflow-wrap: anywhere;
}
.bad {
  color: #a43b26;
}
progress {
  width: 100%;
  accent-color: #146858;
  height: 8px;
  margin: 10px 0;
}
.columns {
  display: grid;
  align-items: center;
  grid-template-columns: minmax(0, 1fr) minmax(88px, 18%) 185px 46px;
  gap: 10px;
}
.columns .row {
  min-width: 0;
}
.columns small {
  display: block;
}
.headings {
  padding: 10px 4px;
  color: #637973;
  background: #f6f8f6;
  font-size: 13px;
}
time {
  font-size: 14px;
}
@media (max-width: 930px) {
  .headings {
    display: none;
  }
  .file {
    grid-template-columns: 1fr 46px;
    gap: 3px;
  }
  .file > * {
    grid-column: 1;
  }
  .file > span::before {
    content: "上传人 · ";
  }
  .file > button {
    grid-column: 2;
    grid-row: 1/4;
  }
}
</style>
