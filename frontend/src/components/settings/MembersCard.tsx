import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";

import { InviteMemberDialog } from "@/components/members/InviteMemberDialog";
import { MembersTable } from "@/components/members/MembersTable";

import {
  listMembers,
  removeMember,
  resetMemberPassword,
  updateRole,
  type Member,
  type Role,
} from "@/services/members";
import { canManageMembers, useMe } from "@/store/me";

export default function MembersCard() {
  const me = useMe((s) => s.data);
  const canManage = canManageMembers(me?.role);

  const [members, setMembers] = useState<Member[]>([]);
  const [loading, setLoading] = useState(true);

  const [inviteOpen, setInviteOpen] = useState(false);
  const [removeTarget, setRemoveTarget] = useState<Member | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const list = await listMembers();
      setMembers(list);
    } catch {
      toast.error("Failed to load members");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleChangeRole(m: Member, role: Role) {
    if (m.role === role) return;
    try {
      const updated = await updateRole(m.membership_id, role);
      setMembers((prev) =>
        prev.map((x) => (x.membership_id === m.membership_id ? updated : x))
      );
      toast.success(`${m.full_name} is now ${role}`);
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Failed to update role");
    }
  }

  async function handleResetPassword(m: Member) {
    try {
      const res = await resetMemberPassword(m.membership_id);
      if (res.email_sent) {
        toast.success(`Password reset link emailed to ${m.email}`);
      } else {
        toast.success(res.message);
      }
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Failed to reset password");
    }
  }

  async function confirmRemove() {
    if (!removeTarget) return;
    try {
      const res = await removeMember(removeTarget.membership_id);
      setMembers((prev) =>
        prev.filter((x) => x.membership_id !== removeTarget.membership_id)
      );
      if (res.email_sent) {
        toast.success(
          `${removeTarget.full_name} removed. We've notified ${removeTarget.email}.`
        );
      } else {
        toast.success(`${removeTarget.full_name} removed`);
      }
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Failed to remove member");
    } finally {
      setRemoveTarget(null);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-[15px] font-medium text-white">
            Members
          </h2>
          <p className="text-[12px] text-white/40">
            Manage who can access {me?.organization?.name ?? "this organization"}.
          </p>
        </div>

        {canManage && (
          <Button
            onClick={() => setInviteOpen(true)}
            className="bg-violet-600 hover:bg-violet-500 h-8 text-[12px] font-medium self-start sm:self-auto"
          >
            <Plus size={14} className="mr-1.5" />
            Invite member
          </Button>
        )}
      </div>

      <div className="rounded-[10px] border border-white/[0.05] overflow-hidden">
        <MembersTable
          members={members}
          loading={loading}
          canManage={canManage}
          currentRole={(me?.role as Role | undefined) ?? null}
          currentMembershipId={me?.membership_id ?? null}
          onChangeRole={handleChangeRole}
          onResetPassword={handleResetPassword}
          onRemove={(m) => setRemoveTarget(m)}
        />
      </div>

      <InviteMemberDialog
        open={inviteOpen}
        onOpenChange={setInviteOpen}
        onCreated={load}
      />

      <AlertDialog
        open={!!removeTarget}
        onOpenChange={(v) => !v && setRemoveTarget(null)}
      >
        <AlertDialogContent className="bg-[#0f0f12] border-white/[0.08]">
          <AlertDialogHeader>
            <AlertDialogTitle className="text-[15px] font-medium">
              Remove {removeTarget?.full_name}?
            </AlertDialogTitle>
            <AlertDialogDescription className="text-[12px] text-white/45">
              They will lose access to {me?.organization?.name ?? "this org"}.
              You can re-invite them later.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className="bg-transparent border-white/[0.08] text-white/70">
              Cancel
            </AlertDialogCancel>
            <AlertDialogAction
              onClick={confirmRemove}
              className="bg-red-600 hover:bg-red-500"
            >
              Remove
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
