import { AgentFrame } from "@/components/agent/agent-frame";

export default function AgentLayout({ children }: LayoutProps<"/agents/[agentId]">) {
  return <AgentFrame>{children}</AgentFrame>;
}
