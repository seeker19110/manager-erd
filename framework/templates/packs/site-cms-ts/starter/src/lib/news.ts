import { getCollection } from "astro:content";

export async function publishedNews() {
  const all = await getCollection("news", ({ data }) => !data.draft);
  return all.sort((a, b) => b.data.date.getTime() - a.data.date.getTime());
}

export function formatDate(date: Date): string {
  return new Intl.DateTimeFormat("vi-VN", { dateStyle: "long", timeZone: "UTC" }).format(date);
}
