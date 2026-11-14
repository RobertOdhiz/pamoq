import { ServiceStatus } from "@/components/service-status";
import { Logo } from "@/components/ui";

export default function StatusPage() {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-10 px-4 py-12 sm:px-8">
      <Logo />
      <ServiceStatus />
    </main>
  );
}
