import { test, expect } from "@playwright/test";
test("private workspace", async ({ page }) => {
  await page.goto("/app/");
  await page.getByText("创建新账号").click();
  await page.getByLabel("用户名").fill("tester");
  await page.getByLabel("邮箱").fill("tester@example.org");
  await page.getByLabel("密码").fill("testpassword");
  await page.getByText("注册并进入").click();
  await page.getByText("文档管理").click();
  await expect(page.getByText("暂无文档")).toBeVisible();
  await page.locator("input[type=file]").setInputFiles([
    { name: "one.txt", mimeType: "text/plain", buffer: Buffer.from("one") },
    { name: "empty.txt", mimeType: "text/plain", buffer: Buffer.alloc(0) },
    { name: "two.md", mimeType: "text/markdown", buffer: Buffer.from("# two") },
  ]);
  await expect(page.getByText("空文件")).toBeVisible();
  await expect(page.locator(".docs .file")).toHaveCount(2);
  await expect(page.locator(".docs .file").first()).toContainText("tester");
  await expect(page.locator(".docs .file time").first()).toContainText(
    /\d{2}:\d{2}/,
  );
  await page.locator("input[type=file]").setInputFiles([
    { name: "renamed.txt", mimeType: "text/plain", buffer: Buffer.from("one") },
    { name: "one.txt", mimeType: "text/plain", buffer: Buffer.from("changed") },
    {
      name: "copy.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("changed"),
    },
  ]);
  await expect(page.getByText(/已上传过，内容与/)).toBeVisible();
  await expect(page.getByText(/与本批/)).toBeVisible();
  await expect(page.locator(".docs .file")).toHaveCount(3);
  const search = page.getByLabel("搜索已入库文档");
  await search.fill("ONE");
  await expect(page.locator(".docs .file")).toHaveCount(2);
  await page.getByLabel(/仅完整同名/).check();
  await expect(page.locator(".docs .file")).toHaveCount(0);
  await search.fill("ONE.TXT");
  await expect(page.locator(".docs .file")).toHaveCount(2);
  await page.getByText("新建对话").click();
  const input = page.getByLabel("问题");
  await input.fill("第一问");
  await input.press("Enter");
  await expect(page.locator("nav")).toContainText("第一问");
  await expect(page.locator(".answer")).toHaveText("首轮回答");
  const guest = await page.request.post("/auth/register", {
    data: {
      username: "guest",
      email: "guest@example.org",
      password: "testpassword",
    },
  });
  const token = (await guest.json()).access_token;
  const kb = await page.getByLabel("切换知识库").inputValue();
  await page.getByRole("button", { name: "管理后台" }).click();
  await page.getByPlaceholder("已注册的用户名").fill("guest");
  await page.getByRole("button", { name: "添加成员" }).click();
  const role = page.getByLabel("guest 的角色");
  await expect(role).toHaveValue("viewer");
  const members = "/knowledge-bases/" + kb + "/members";
  const resp = await page.request.get(members, {
    headers: { Authorization: "Bearer " + token },
  });
  expect(resp.status()).toBe(403);
  await role.selectOption("editor");
  await expect(role).toHaveValue("editor");
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByTitle("移除 guest").click();
  await expect(role).toHaveCount(0);
  await page.getByText("返回问答").click();
  await expect(page.locator(".answer")).toHaveText("首轮回答");
  await input.fill("追问");
  await input.press("Enter");
  await expect(page.locator(".answer").last()).toHaveText("连续回答");
  await page.reload();
  await page.getByRole("button", { name: "历史对话" }).click();
  const history = page.getByRole("dialog", { name: "历史对话" });
  await history.getByRole("searchbox").fill("连续回答");
  await history.getByRole("button", { name: "搜索" }).click();
  await expect(history.getByText("2 轮问答", { exact: false })).toBeVisible();
  await history.getByText("第一问").click();
  await expect(page.locator(".answer")).toHaveCount(2);
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByTitle("删除会话").click();
  await expect(page.locator("nav .row")).toHaveCount(0);
});
