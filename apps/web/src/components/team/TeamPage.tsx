import { Save, UserCog, UserPlus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, ROLE_LABELS, type Role, type Team, type TeamMember, teamApi } from "@/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

const ROLES: Role[] = ["owner", "admin", "ar", "ap", "buyer", "sales", "viewer"];

function failureText(failure: unknown) {
  return failure instanceof ApiError ? failure.message : "Could not save.";
}

// Team & roles: who works in the company with which roles, and the limits of the roles (owners and admins change them).
export function TeamPage() {
  const { alias = "" } = useParams();
  const [team, setTeam] = useState<Team | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<TeamMember | null>(null);
  const [roles, setRoles] = useState<Role[]>([]);
  const [limits, setLimits] = useState<Record<string, string>>({});
  const [inviting, setInviting] = useState(false);
  const [invite, setInvite] = useState<{ name: string; email: string; roles: Role[] }>({ name: "", email: "", roles: ["viewer"] });
  const [sending, setSending] = useState(false);

  const show = useCallback((next: Team) => {
    setTeam(next);
    setLimits(Object.fromEntries(next.limits.map((l) => [`${l.role}/${l.setting}`, String(Number(l.value))])));
  }, []);

  useEffect(() => {
    teamApi.team(alias).then(show).catch((failure) => setError(failureText(failure)));
  }, [alias, show]);

  async function saveRoles() {
    if (!editing) return;
    try {
      show(await teamApi.setRoles(alias, editing.user_id, roles));
      setEditing(null);
      toast.success(roles.length ? "Roles saved." : `${editing.name} was removed from the company.`);
    } catch (failure) {
      toast.error(failureText(failure));
    }
  }

  async function sendInvite() {
    if (!invite.name.trim() || !invite.email.includes("@") || invite.roles.length === 0) {
      toast.error("Enter a name, an email address and at least one role.");
      return;
    }
    setSending(true);
    try {
      const result = await teamApi.invite(alias, invite.name.trim(), invite.email.trim(), invite.roles);
      show(result.team);
      setInviting(false);
      setInvite({ name: "", email: "", roles: ["viewer"] });
      toast.success(result.email_sent
        ? `Invitation sent to ${invite.email.trim()}: they choose a password from the email, then sign in.`
        : `${invite.name.trim()} already has a sign-in: they will see this company next time they sign in.`);
    } catch (failure) {
      toast.error(failureText(failure));
    } finally {
      setSending(false);
    }
  }

  async function saveLimit(role: string, setting: string) {
    try {
      show(await teamApi.setLimit(alias, role, setting, limits[`${role}/${setting}`]));
      toast.success("Limit saved.");
    } catch (failure) {
      toast.error(failureText(failure));
    }
  }

  if (error) return <p className="text-destructive">{error}</p>;
  if (!team) return <Skeleton className="h-96" />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="space-y-1">
        <h1 className="flex items-center gap-2 text-3xl font-semibold tracking-tight">
          <UserCog className="size-7" aria-hidden="true" /> Team &amp; roles
        </h1>
        <p className="max-w-3xl text-muted-foreground">
          Everyone who works in this company and what they may do. {team.can_manage
            ? "As an owner or admin you change roles and the limits below; only owners make or remove owners."
            : "Only owners and admins change roles and limits."}
        </p>
      </div>
      {team.can_manage && (
        <Button onClick={() => setInviting(true)}><UserPlus aria-hidden="true" /> Invite a person</Button>
      )}
      </div>

      <Card className="p-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Person</TableHead>
              <TableHead>Roles</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {team.members.map((member) => (
              <TableRow key={member.user_id}>
                <TableCell>
                  <p className="font-medium">{member.name}{member.is_you && <span className="text-muted-foreground"> (you)</span>}</p>
                  <p className="text-xs text-muted-foreground">{member.email}</p>
                </TableCell>
                <TableCell>
                  <div className="flex flex-wrap gap-1">
                    {member.roles.map((role) => <Badge key={role} variant="secondary">{ROLE_LABELS[role] ?? role}</Badge>)}
                  </div>
                </TableCell>
                <TableCell className="text-right">
                  {team.can_manage && (
                    <Button size="sm" variant="outline" onClick={() => { setEditing(member); setRoles(member.roles); }}>
                      Change roles
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Role limits</CardTitle>
          <CardDescription>When work needs an owner's or admin's approval.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {team.limits.map((limit) => {
            const key = `${limit.role}/${limit.setting}`;
            return (
              <div key={key} className="flex flex-wrap items-center gap-3">
                <div className="min-w-64 flex-1">
                  <p className="text-sm font-medium">{ROLE_LABELS[limit.role]}: {limit.label}</p>
                  <p className="text-xs text-muted-foreground">Default {Number(limit.default)}{limit.unit === "percent" ? " %" : ""}</p>
                </div>
                <Input
                  aria-label={limit.label}
                  type="number"
                  min="0"
                  step="0.01"
                  className="w-32"
                  value={limits[key] ?? ""}
                  disabled={!team.can_manage}
                  onChange={(e) => setLimits({ ...limits, [key]: e.target.value })}
                />
                <span className="w-6 text-sm text-muted-foreground">{limit.unit === "percent" ? "%" : ""}</span>
                {team.can_manage && (
                  <Button size="sm" variant="outline" aria-label={`Save ${limit.label}`}
                          disabled={limits[key] === "" || limits[key] === String(Number(limit.value))}
                          onClick={() => void saveLimit(limit.role, limit.setting)}>
                    <Save aria-hidden="true" /> Save
                  </Button>
                )}
              </div>
            );
          })}
        </CardContent>
      </Card>

      <Dialog open={inviting} onOpenChange={setInviting}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Invite a person</DialogTitle>
            <DialogDescription>
              New people get an email to choose their password, then sign in and see this company with these roles.
            </DialogDescription>
          </DialogHeader>
          <div className="grid gap-3">
            <Input aria-label="Name" placeholder="Full name" value={invite.name} maxLength={200}
                   onChange={(e) => setInvite({ ...invite, name: e.target.value })} />
            <Input aria-label="Email" type="email" placeholder="name@company.com" value={invite.email} maxLength={320}
                   onChange={(e) => setInvite({ ...invite, email: e.target.value })} />
            <div className="grid grid-cols-2 gap-3 pt-1">
              {ROLES.map((role) => (
                <label key={role} className="flex items-center gap-2 text-sm">
                  <Checkbox
                    checked={invite.roles.includes(role)}
                    onCheckedChange={(v) => setInvite({ ...invite, roles: v === true ? [...invite.roles, role] : invite.roles.filter((r) => r !== role) })}
                  />
                  {ROLE_LABELS[role]}
                </label>
              ))}
            </div>
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setInviting(false)}>Cancel</Button>
            <Button disabled={sending} onClick={() => void sendInvite()}>{sending ? "Sending…" : "Send invitation"}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={editing !== null} onOpenChange={(open) => !open && setEditing(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Roles of {editing?.name}</DialogTitle>
            <DialogDescription>Untick every role to remove the person from the company.</DialogDescription>
          </DialogHeader>
          <div className="grid grid-cols-2 gap-3">
            {ROLES.map((role) => (
              <label key={role} className="flex items-center gap-2 text-sm">
                <Checkbox
                  checked={roles.includes(role)}
                  onCheckedChange={(v) => setRoles(v === true ? [...roles, role] : roles.filter((r) => r !== role))}
                />
                {ROLE_LABELS[role]}
              </label>
            ))}
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setEditing(null)}>Cancel</Button>
            <Button onClick={() => void saveRoles()}>Save roles</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
