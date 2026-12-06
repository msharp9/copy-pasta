import { siteName } from "@/lib/site";

export default function App() {
  return (
    <main className="flex min-h-screen items-center justify-center p-8">
      <h1 className="text-4xl font-semibold tracking-tight">{siteName}</h1>
    </main>
  );
}
