<script setup lang="ts">
import { ref, onMounted } from "vue";
import { History, X, ArrowRight } from "lucide-vue-next";
import { api, type Conversation } from "./api";
interface Item extends Conversation {
  updated_at: string;
  rounds: number;
}
const props = defineProps<{ base: string; name: string }>();
defineEmits<{ close: []; open: [id: string] }>();
const dialog = ref<HTMLDialogElement>();
const items = ref<Item[]>([]),
  query = ref(""),
  applied = ref(""),
  loading = ref(false),
  more = ref(false),
  error = ref("");
const formatter = new Intl.DateTimeFormat("zh-CN", {
  dateStyle: "medium",
  timeStyle: "short",
});
async function load(append = false) {
  if (loading.value) return;
  if (!append) {
    items.value = [];
    applied.value = query.value.trim();
    more.value = false;
  }
  loading.value = true;
  error.value = "";
  try {
    const result = await api<{ items: Item[]; more: boolean }>(
      props.base + "/conversations/search",
      { query: applied.value, offset: items.value.length },
    );
    items.value = [
      ...new Map(
        [...items.value, ...result.items].map((i) => [i.id, i]),
      ).values(),
    ];
    more.value = result.more;
  } catch (e) {
    items.value = [];
    more.value = false;
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}
onMounted(() => {
  dialog.value?.showModal();
  load();
});
</script>
<template>
  <dialog ref="dialog" aria-label="历史对话" @close="$emit('close')">
    <div class="row">
      <History />
      <h1>历史对话</h1>
      <button aria-label="关闭历史对话" @click="$emit('close')"><X /></button>
    </div>
    <small>{{ name }} · 仅显示你在此知识库的对话</small>
    <form class="row" @submit.prevent="load()">
      <input
        type="search"
        v-model="query"
        placeholder="搜索问题或回答"
        aria-label="搜索问题或回答"
        autofocus
        maxlength="120"
        :disabled="loading"
        @input="if (!query && applied) load();"
      />
      <button class="primary" :disabled="loading">搜索</button>
    </form>
    <div class="records" aria-live="polite">
      <p v-if="error" class="error">{{ error }}</p>
      <p v-else-if="!loading && !items.length">
        {{
          applied
            ? "没有匹配的对话，试试其他关键词。"
            : "还没有聊天记录，完成问答后会自动保存在这里。"
        }}
      </p>
      <button
        v-for="item in items"
        :key="item.id"
        class="record"
        @click="$emit('open', item.id)"
      >
        <span
          >{{ item.title
          }}<small
            >{{ formatter.format(new Date(item.updated_at)) }} ·
            {{ item.rounds }} 轮问答</small
          ></span
        ><ArrowRight />
      </button>
      <p v-if="loading">正在加载…</p>
      <button v-else-if="more" @click="load(true)">加载更多</button>
    </div>
  </dialog>
</template>
<style scoped>
dialog {
  width: min(94vw, 640px);
  padding: 24px;
  max-height: 85dvh;
  border: 0;
  border-radius: 18px;
  color: #203531;
}
dialog::backdrop {
  background: #163d3566;
}
h1 {
  flex: 1;
  margin: 0;
  font-size: 21px;
}
small {
  display: block;
  overflow-wrap: anywhere;
}
form {
  margin: 18px 0;
}
input {
  flex: 1;
}
.records {
  max-height: 52dvh;
  overflow: auto;
}
.record {
  width: 100%;
  padding: 14px;
  border-bottom: 1px solid #edf2ef;
}
.record small {
  margin-top: 3px;
}
</style>
