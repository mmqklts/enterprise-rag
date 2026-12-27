<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import {
  Layers,
  LogOut,
  Plus,
  Files,
  MessageCircle,
  Settings,
  UserRound,
  History,
  Trash2,
} from "lucide-vue-next";
import { api, key, type KB, type Account, type Conversation } from "./api";
import Chat from "./Chat.vue";
import Documents from "./Documents.vue";
import Admin from "./Admin.vue";
import HistoryDialog from "./HistoryDialog.vue";
const browsing = ref(false),
  revision = ref(0);
function revisit(id: string) {
  browsing.value = false;
  revision.value++;
  open(id);
}
import Password from "./Password.vue";
const initial = new URLSearchParams(location.hash.slice(1));
const initialCode = ref(initial.get("reset") || "");
const recovery = ref(!!initialCode.value),
  profile = ref(false),
  notice = ref("");
if (recovery.value) {
  history.replaceState(null, "", location.pathname);
  sessionStorage.removeItem(key);
}
function changed(name: string) {
  sessionStorage.removeItem(key);
  initialCode.value = "";
  recovery.value = profile.value = register.value = false;
  me.value = undefined;
  kb.value = undefined;
  list.value = [];
  open();
  username.value = name;
  password.value = "";
  notice.value = "密码已更新，请使用新密码登录。";
}
const me = ref<Account>(),
  kb = ref<KB>(),
  register = ref(false),
  username = ref(initial.get("user") || ""),
  password = ref(""),
  email = ref("");
const error = ref(""),
  busy = ref(false),
  docs = ref(false),
  admin = ref(false),
  current = ref(""),
  list = ref<Conversation[]>([]);
const base = computed(() => "/knowledge-bases/" + kb.value?.id);
const roles = { owner: "所有者", editor: "编辑者", viewer: "只读" };
async function run(fn: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await fn();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function refresh() {
  list.value = await api<Conversation[]>(base.value + "/conversations");
}
function open(id = "") {
  admin.value = false;
  current.value = id;
  docs.value = false;
  error.value = "";
}
async function select(k: KB) {
  kb.value = k;
  open();
  list.value = [];
  await refresh();
}
async function init(account: Account) {
  if (account.access_token) sessionStorage.setItem(key, account.access_token);
  me.value = account;
  password.value = "";
  if (account.knowledge_bases.length) await select(account.knowledge_bases[0]);
}
function login() {
  run(async () =>
    init(
      await api<Account>(register.value ? "/auth/register" : "/auth/login", {
        username: username.value,
        password: password.value,
        ...(register.value ? { email: email.value } : {}),
      }),
    ),
  );
}
function logout() {
  sessionStorage.removeItem(key);
  location.reload();
}
onMounted(() => {
  if (sessionStorage.getItem(key))
    run(async () => init(await api<Account>("/auth/me")));
});
function create() {
  const name = prompt("新知识库名称")?.trim();
  if (name)
    run(async () => {
      const k = await api<KB>("/knowledge-bases", { name });
      me.value!.knowledge_bases.push(k);
      await select(k);
    });
}
function remove(id: string) {
  if (confirm("永久删除这段对话及其引用记录？"))
    run(async () => {
      await api(base.value + "/conversations/" + id, undefined, "DELETE");
      if (current.value === id) open();
      await refresh();
    });
}
function saved(id: string) {
  current.value = id;
  run(refresh);
}
</script>
<template>
  <section v-if="!me" class="entry">
    <Password
      v-if="recovery"
      :profile="false"
      :name="username"
      :initial-code="initialCode"
      @close="
        recovery = false;
        initialCode = '';
      "
      @success="changed"
    />
    <form v-else class="login" @submit.prevent="login">
      <strong class="brand"><Layers /> 知页</strong>
      <h1>{{ register ? "创建账号" : "登录工作区" }}</h1>
      <label
        >{{ register ? "用户名" : "用户名或邮箱"
        }}<input
          v-model.trim="username"
          required
          :placeholder="
            register ? '英文字母、数字或 _ . -' : '请输入用户名或邮箱'
          "
          autocomplete="username"
      /></label>
      <label v-if="register"
        >邮箱<input v-model.trim="email" type="email" required
      /></label>
      <label
        >密码<input
          v-model="password"
          type="password"
          :minlength="register ? 8 : 1"
          required
          :autocomplete="register ? 'new-password' : 'current-password'"
      /></label>
      <small v-if="notice && !register">{{ notice }}</small>
      <p class="error" v-if="error">{{ error }}</p>
      <button class="primary" :disabled="busy">
        {{ register ? "注册并进入" : "登录" }}
      </button>
      <button
        type="button"
        @click="
          register = !register;
          error = '';
        "
      >
        {{ register ? "已有账号，登录" : "创建新账号" }}
      </button>
      <button
        v-if="!register"
        type="button"
        :disabled="busy"
        @click="
          password = '';
          error = '';
          recovery = true;
        "
      >
        忘记密码？
      </button>
    </form>
  </section>
  <div v-else class="shell">
    <div
      v-if="profile"
      class="profile-overlay"
      role="dialog"
      aria-modal="true"
      aria-label="个人中心"
    >
      <Password
        profile
        :name="me.username"
        initial-code=""
        @close="profile = false"
        @success="changed"
      />
    </div>
    <aside>
      <strong class="brand"><Layers /> 知页</strong>
      <div class="row">
        <select
          aria-label="切换知识库"
          :value="kb?.id"
          :disabled="busy"
          @change="
            run(() =>
              select(
                me!.knowledge_bases[
                  ($event.target as HTMLSelectElement).selectedIndex
                ],
              ),
            )
          "
        >
          <option v-for="k in me.knowledge_bases" :key="k.id" :value="k.id">
            {{ k.name }}
          </option>
        </select>
        <button @click="create" title="创建知识库" :disabled="busy">
          <Plus />
        </button>
      </div>
      <button class="primary" :disabled="busy || !kb" @click="open()">
        <MessageCircle />新建对话
      </button>
      <button
        :class="{ active: docs }"
        :disabled="busy || !kb"
        @click="
          admin = false;
          docs = true;
        "
      >
        <Files />文档管理
      </button>
      <button
        class="history-link"
        :disabled="busy || !kb"
        @click="browsing = true"
      >
        <History />历史对话
      </button>
      <small>最近对话</small>
      <nav>
        <div
          v-for="item in list.slice(0, 8)"
          :key="item.id"
          class="row"
          :class="{ active: current === item.id && !docs && !admin }"
        >
          <button :disabled="busy" class="wide" @click="open(item.id)">
            <span>{{ item.title }}</span>
          </button>
          <button :disabled="busy" @click="remove(item.id)" title="删除会话">
            <Trash2 />
          </button>
        </div>
      </nav>
      <footer class="row">
        <button
          title="个人中心"
          aria-label="个人中心"
          :disabled="busy"
          @click="profile = true"
        >
          <UserRound /><span>{{ me.username }}</span></button
        ><button @click="logout" title="退出">
          <LogOut />
        </button>
      </footer>
    </aside>
    <main>
      <header class="row">
        {{ admin ? "管理后台" : docs ? "文档管理" : "知识问答"
        }}<small v-if="kb">{{ roles[kb.role] }}</small>
        <button
          v-if="kb && kb.role !== 'viewer'"
          @click="
            admin = !admin;
            docs = false;
          "
          :disabled="busy"
        >
          <Settings />{{ admin ? "返回问答" : "管理后台" }}
        </button>
      </header>
      <div v-if="error" class="error">{{ error }}</div>
      <template v-if="kb">
        <HistoryDialog
          v-if="browsing"
          :base="base"
          :name="kb.name"
          @close="browsing = false"
          @open="revisit"
        />
        <Admin
          v-if="admin"
          :key="kb.id"
          :kb="kb"
          :base="base"
          @documents="
            admin = false;
            docs = true;
          "
        />
        <Documents
          v-if="docs"
          :key="kb.id"
          :base="base"
          :editable="kb.role !== 'viewer'"
          @submitting="busy = $event"
        />
        <div class="chat" v-show="!admin && !docs">
          <Chat
            :key="kb.id + '-' + revision"
            :base="base"
            :id="current"
            @saved="saved"
            @busy="busy = $event"
          />
        </div>
      </template>
      <button v-else @click="create">创建第一个知识库</button>
    </main>
  </div>
</template>
