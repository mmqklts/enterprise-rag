<script setup lang="ts">
import { ref } from "vue";
import { api } from "./api";
const props = defineProps<{
  profile: boolean;
  name: string;
  initialCode: string;
}>();
const emit = defineEmits<{ close: []; success: [name: string] }>();
const username = ref(props.name),
  code = ref(props.initialCode),
  current = ref(""),
  password = ref(""),
  confirm = ref("");
const backup = ref(false),
  generated = ref(""),
  busy = ref(false),
  error = ref("");
async function submit() {
  if (busy.value) return;
  error.value = "";
  if (!backup.value && password.value !== confirm.value) {
    error.value = "两次输入的新密码不一致";
    return;
  }
  busy.value = true;
  try {
    if (backup.value) {
      generated.value = (
        await api<{ code: string }>("/auth/recovery-code", {
          current_password: current.value,
        })
      ).code;
      current.value = "";
      return;
    }
    if (props.profile)
      await api("/auth/change-password", {
        current_password: current.value,
        new_password: password.value,
      });
    else
      await api("/auth/reset-password", {
        username: username.value,
        code: code.value,
        new_password: password.value,
      });
    emit("success", username.value);
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <form class="login" @submit.prevent="submit">
    <strong>{{ profile ? "个人中心 · " + name : "知页 · 账号找回" }}</strong>
    <h1>{{ backup ? "备用恢复码" : profile ? "修改密码" : "重置密码" }}</h1>
    <template v-if="generated">
      <p>
        请妥善保存，关闭后不再显示。有效期一年，仅可使用一次。重新生成或改密后失效。
      </p>
      <input
        aria-label="备用恢复码"
        readonly
        :value="generated"
        @focus="($event.target as HTMLInputElement).select()"
      />
    </template>
    <template v-else>
      <template v-if="!profile">
        <label
          >用户名或邮箱<input
            v-model.trim="username"
            autocomplete="username"
            required
            maxlength="255"
        /></label>
        <label
          >一次性恢复码<input
            v-model.trim="code"
            type="password"
            autocomplete="off"
            required
            maxlength="128"
        /></label>
        <small>使用个人中心保存的备用码，或联系本机管理员获取临时码。</small>
      </template>
      <label v-else
        >当前密码<input
          type="password"
          v-model="current"
          autocomplete="current-password"
          required
          maxlength="128"
      /></label>
      <small v-if="backup">生成后旧恢复码将失效。请保存在密码管理器中。</small>
      <template v-else>
        <label
          >新密码<input
            type="password"
            v-model="password"
            autocomplete="new-password"
            required
            minlength="8"
            maxlength="128"
            placeholder="8 至 128 个字符"
        /></label>
        <label
          >确认新密码<input
            type="password"
            v-model="confirm"
            autocomplete="new-password"
            required
            minlength="8"
            maxlength="128"
        /></label>
        <small>保存后需要重新登录，之前的恢复码也会失效。</small>
      </template>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button class="primary" :disabled="busy">
        {{ backup ? "生成恢复码" : "保存新密码" }}
      </button>
      <button
        v-if="profile"
        type="button"
        :disabled="busy"
        @click="
          backup = !backup;
          error = '';
          password = confirm = current = '';
        "
      >
        {{ backup ? "返回修改密码" : "生成备用恢复码" }}
      </button>
    </template>
    <button type="button" :disabled="busy" @click="emit('close')">
      {{ profile ? "返回工作区" : "返回登录" }}
    </button>
  </form>
</template>
