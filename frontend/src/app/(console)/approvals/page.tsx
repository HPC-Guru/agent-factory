"use client";

import { Inbox, Send } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";

import { Notice, Page, PageHeader } from "@/components/page/page";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { ApprovalCard } from "@/components/workspace/approval-card";
import { type ApprovalFilter, useApprovals, useSettingsInfo } from "@/lib/api/queries";
import { ease } from "@/lib/motion";

export default function ApprovalsPage() {
  const [filter, setFilter] = useState<ApprovalFilter>("pending");
  const approvals = useApprovals(filter);
  const settings = useSettingsInfo();
  const telegram = settings.data?.telegram;

  return (
    <Page>
      <PageHeader
        eyebrow="Inbox"
        title="Approvals"
        description="Actions with side effects that your agents want to take. Nothing runs until you decide."
        actions={
          <Segmented<ApprovalFilter>
            label="Show approvals"
            value={filter}
            onChange={setFilter}
            options={[
              { value: "pending", label: "Pending" },
              { value: "approved", label: "Approved" },
              { value: "rejected", label: "Rejected" },
              { value: "all", label: "All" },
            ]}
          />
        }
      />

      {telegram?.enabled && telegram.linked_chats > 0 && (
        <p className="mb-5 flex items-center gap-2 text-sm text-muted-foreground">
          <Send className="size-4" aria-hidden />
          Mirrored to Telegram ({telegram.linked_chats} linked {telegram.linked_chats === 1 ? "chat" : "chats"}) —
          decide in either place.
        </p>
      )}

      {approvals.isPending ? (
        <div className="flex flex-col gap-3">
          <Skeleton className="h-48 rounded-2xl" />
          <Skeleton className="h-48 rounded-2xl" />
        </div>
      ) : approvals.data?.length === 0 ? (
        <Notice
          icon={<Inbox className="size-5" />}
          title={filter === "pending" ? "Nothing waiting on you" : "No approvals here"}
        >
          {filter === "pending"
            ? "When a Supervised agent wants to take an action with side effects, it appears here and pauses until you decide."
            : "Decided approvals will be listed here."}
        </Notice>
      ) : (
        <ul className="flex flex-col gap-4">
          <AnimatePresence initial={false}>
            {approvals.data?.map((approval) => (
              <motion.li
                key={approval.id}
                layout
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, x: 24, transition: { duration: 0.2 } }}
                transition={{ duration: 0.35, ease: ease.outExpo }}
              >
                <ApprovalCard approval={approval} showAgent />
              </motion.li>
            ))}
          </AnimatePresence>
        </ul>
      )}
    </Page>
  );
}
