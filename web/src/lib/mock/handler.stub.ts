// 生产构建替身：NEXT_PUBLIC_MOCK !== "1" 时由 next.config.mjs 的 resolveAlias
// 把 "@/lib/mock/handler" 指到这里，避免把 4281 行演示数据（data.ts）打进生产包。
// 真实运行时 MOCK 恒为 false，这些函数不会被调用；保留签名只为类型检查通过。

export async function mockHandle<T>(_method: string, _path: string, _body?: BodyInit | null): Promise<T> {
  throw new Error("mock mode is disabled in this build");
}

export function mockTaskFileURL(_path: string, _action: string): string {
  return "";
}
