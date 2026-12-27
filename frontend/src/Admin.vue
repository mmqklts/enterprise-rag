<script setup lang="ts">
import { ref, onMounted } from "vue";
import { Files, Users, Blocks, ArrowRight, Trash2 } from "lucide-vue-next";
import { api, type KB, type Doc } from "./api";
interface Member {
  user_id: number;
  username: string;
  role: KB["role"];
}
const props = defineProps<{ kb: KB; base: string }>();
defineEmits<{ documents: [] }>();
const members = ref<Member[]>([]),
  docs = ref<Doc[]>([]),
  username = ref(""),
  role = ref("viewer");
const path = props.base + "/members";
const busy = ref(false),
  loaded = ref(false),
  error = ref("");
async function refresh(change?: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    if (change) await change();
    const [files, people] = await Promise.all([
      api<Doc[]>(props.base + "/documents"),
      props.kb.role === "owner" ? api<Member[]>(path) : Promise.resolve([]),
    ]);
    docs.value = files;
    members.value = people;
    loaded.value = true;
  } catch (e) {
    error.value = (e as Error).message;
    loaded.value = false;
  } finally {
    busy.value = false;
  }
}
onMounted(() => refresh());
function add() {
  if (!username.value) return;
  refresh(async () => {
    await api(path, { username: username.value, role: role.value });
    username.value = "";
    role.value = "viewer";
  });
}
function update(m: Member, e: Event) {
  const select = e.target as HTMLSelectElement;
  const next = select.value;
  select.value = m.role;
  refresh(() => api<void>(path + "/" + m.user_id, { role: next }, "PATCH"));
}
function remove(m: Member) {
  if (confirm("移除 " + m.username + " 对当前知识库的访问权限？"))
    refresh(() => api<void>(path + "/" + m.user_id, undefined, "DELETE"));
}
</script>
<template>
  <section class="scroll docs admin">
    <div class="row">
      <h1>{{ kb.name }}</h1>
      <button :disabled="busy" @click="refresh()">刷新</button>
    </div>
    <div class="error" v-if="error" role="alert">
      {{ error }} · 请刷新后重试
    </div>
    <p v-if="busy">正在更新…</p>
    <template v-if="loaded">
      <div class="metrics">
        <div>
          <small class="row"><Files />已入库文档</small><b>{{ docs.length }}</b>
        </div>
        <div>
          <small class="row"><Blocks />文档分块</small
          ><b>{{ docs.reduce((n, d) => n + d.chunk_count, 0) }}</b>
        </div>
        <div v-if="kb.role === 'owner'">
          <small class="row"><Users />成员人数</small
          ><b>{{ members.length }}</b>
        </div>
      </div>
      <button class="primary" @click="$emit('documents')">
        管理文档 <ArrowRight />
      </button>
      <template v-if="kb.role === 'owner'">
        <h2>成员管理</h2>
        <p>只读成员可以问答和查阅文档，编辑者还可以上传和删除文档。</p>
        <form class="row" @submit.prevent="add">
          <input
            v-model.trim="username"
            placeholder="已注册的用户名"
            maxlength="64"
            required
          />
          <select v-model="role" aria-label="新成员角色">
            <option value="viewer">只读</option>
            <option value="editor">编辑者</option>
          </select>
          <button class="primary" :disabled="busy || !username">
            添加成员
          </button>
        </form>
        <div v-for="m in members" :key="m.user_id" class="row file">
          <span>{{ m.username }}</span>
          <small v-if="m.role === 'owner'">所有者</small>
          <template v-else>
            <select
              :value="m.role"
              :aria-label="m.username + ' 的角色'"
              :disabled="busy"
              @change="update(m, $event)"
            >
              <option value="viewer">只读</option>
              <option value="editor">编辑者</option>
            </select>
            <button
              :title="'移除 ' + m.username"
              :disabled="busy"
              @click="remove(m)"
            >
              <Trash2 />
            </button>
          </template>
        </div> </template
    ></template>
  </section>
</template>
<style scoped>
.admin {
  width: min(100%, 1050px);
  margin: auto;
}
.admin h1 {
  flex: 1;
  overflow-wrap: anywhere;
  margin: 0;
}
.metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(125px, 1fr));
  gap: 14px;
  margin: 22px 0;
}
.metrics > div {
  border: 1px solid #d9e8e2;
  padding: 18px;
  border-radius: 16px;
  background: #f6faf7;
}
b {
  font-size: 30px;
  color: #146858;
}
h2 {
  margin: 36px 0 0;
  font-size: 19px;
}
form {
  flex-wrap: wrap;
  margin: 20px 0;
}
form input {
  flex-basis: 150px;
}
select {
  flex: none;
}
</style>
