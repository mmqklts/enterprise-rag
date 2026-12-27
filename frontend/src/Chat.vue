<script setup lang="ts">
import { ref, watch, nextTick, onBeforeUnmount } from "vue";
import { ArrowUp, BookOpen, Square, Layers, X } from "lucide-vue-next";
import MarkdownIt from "markdown-it";
import { api, stream, type Turn, type Source } from "./api";
const props = defineProps<{ base: string; id: string }>();
const emit = defineEmits<{ saved: [id: string]; busy: [value: boolean] }>();
const path = props.base + "/conversations";
const turns = ref<Turn[]>([]),
  text = ref(""),
  error = ref(""),
  sending = ref(false),
  panel = ref<Source>(),
  box = ref<HTMLElement>();
const labels: Record<string, string> = {
  list_documents: "查看文档",
  search_knowledge_base: "检索知识库",
  read_source_chunk: "读取原文",
};
const md = new MarkdownIt({ html: false, breaks: true }).disable([
  "image",
  "link",
  "autolink",
]);
let ctrl: AbortController | undefined;
let savedId = "";
function bottom() {
  nextTick(() => {
    if (box.value) box.value.scrollTop = box.value.scrollHeight;
  });
}
watch(
  () => props.id,
  async (id) => {
    if (id && id === savedId) {
      savedId = "";
      return;
    }
    turns.value = [];
    panel.value = undefined;
    error.value = "";
    text.value = "";
    if (!id) return;
    emit("busy", true);
    try {
      turns.value = await api<Turn[]>(path + "/" + id);
      bottom();
    } catch (e) {
      error.value = (e as Error).message;
    } finally {
      emit("busy", false);
    }
  },
  { immediate: true },
);
onBeforeUnmount(() => ctrl?.abort());
async function ask() {
  const question = text.value.trim();
  if (!question || sending.value) return;
  error.value = "";
  text.value = "";
  sending.value = true;
  emit("busy", true);
  panel.value = undefined;
  turns.value.push({
    question,
    result: { answer: "", trace: [], sources: [], citation_status: "" },
  });
  const turn = turns.value.at(-1)!;
  bottom();
  ctrl = new AbortController();
  let cid = "";
  try {
    await stream(
      path + "/stream",
      { question, conversation_id: props.id || null },
      ctrl.signal,
      (p) => {
        if (p.type === "start") cid = p.data;
        if (p.type === "step") {
          turn.result.trace.push(p.data);
          turn.result.answer = "";
        }
        if (p.type === "delta") turn.result.answer += p.data;
        if (p.type === "done") turn.result = p.data;
        bottom();
      },
    );
    savedId = cid === props.id ? "" : cid;
    emit("busy", false);
    emit("saved", cid);
  } catch (e) {
    turns.value.pop();
    text.value = question;
    error.value = ctrl.signal.aborted
      ? "已停止接收，问题已放回输入框"
      : (e as Error).message;
    emit("busy", false);
  } finally {
    sending.value = false;
    ctrl = undefined;
  }
}
</script>
<template>
  <div class="chat">
    <section ref="box" class="scroll">
      <div class="welcome" v-if="!turns.length">
        <Layers />
        <h1>想从资料里了解什么？</h1>
        <p>根据当前知识库回答，附上可核对的原文。</p>
        <button @click="text = '当前知识库有哪些文档？'">
          <BookOpen />查看知识库中的文档
        </button>
      </div>
      <article v-for="(t, i) in turns" :key="i">
        <div class="question">{{ t.question }}</div>
        <strong class="row"><Layers />知页</strong>
        <details
          v-if="t.result.trace.length"
          :open="sending && i === turns.length - 1"
        >
          <summary>执行记录 · {{ t.result.trace.length }} 步</summary>
          <p v-for="s in t.result.trace">
            {{ labels[s.tool] || s.tool }} · {{ s.status }} ·
            {{ Math.round(s.duration_ms) }} ms<br />{{ s.summary }}
          </p>
        </details>
        <div
          v-if="t.result.answer"
          class="answer"
          v-html="md.render(t.result.answer)"
        ></div>
        <p v-else>正在核对资料…</p>
        <small
          v-if="
            t.result.citation_status &&
            !['ok', 'not_required'].includes(t.result.citation_status)
          "
          >引用未完全通过校验，请核对原文。</small
        >
        <button class="cite" v-for="s in t.result.sources" @click="panel = s">
          [{{ s.index }}] {{ s.filename }}
          {{ s.page ? "· 第 " + s.page + " 页" : "" }}
        </button>
      </article>
    </section>
    <div class="composer">
      <p v-if="error" class="error">{{ error }}</p>
      <form class="row" @submit.prevent="ask">
        <textarea
          aria-label="问题"
          :disabled="sending"
          maxlength="4000"
          rows="2"
          v-model="text"
          @keydown.enter.exact="
            (e) => {
              if (!e.isComposing) {
                e.preventDefault();
                ask();
              }
            }
          "
          placeholder="输入问题，Shift + Enter 换行"
        ></textarea>
        <button
          v-if="sending"
          type="button"
          title="停止接收"
          @click="ctrl?.abort()"
        >
          <Square />
        </button>
        <button v-else class="primary" title="发送" :disabled="!text.trim()">
          <ArrowUp />
        </button>
      </form>
    </div>
  </div>
  <section class="panel" v-if="panel">
    <button @click="panel = undefined"><X />关闭原文</button>
    <h3>{{ panel.filename }}</h3>
    <small v-if="panel.page">第 {{ panel.page }} 页</small>
    <p>{{ panel.text }}</p>
  </section>
</template>
