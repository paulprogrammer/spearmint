
import moment from "moment";
import Link from "~lib/router";
import { useQuery } from "@tanstack/react-query";
import { useUser } from "../store/session";
import { Button } from "@/shadcn/ui/button";
import { v2Json } from "~lib/v2-api";

export default function NotificationsPage() {
  const { user } = useUser();
  const ticketHrefBase = user?.external_user ? "/portal/issue" : "/issue";

  const { data, refetch } = useQuery({
    queryKey: ["v2-notifications"],
    queryFn: () =>
      v2Json<{ items: any[]; unreadCount: number }>(
        `/api/v2/integrations/notifications`
      ),
  });

  const unread = (data?.items || []).filter((e) => !e.read);

  async function markasread(id: string) {
    await v2Json(`/api/v2/integrations/notifications/${id}/read`, {
      method: "POST",
    });
    await refetch();
  }

  return (
    <div>
      <div className="flex flex-col">
        <div className="py-2 px-6 flex flex-row items-center justify-between bg-muted/40 border-b border-border/60">
          <span className="text-sm font-bold text-foreground">
            You have {unread.length} unread notification
            {unread.length === 1 ? "" : "s"}
          </span>
        </div>
        {unread.length > 0 ? (
          unread.map((item) => {
            return (
              <Link
                key={item.id}
                href={item.ticketId ? `${ticketHrefBase}/${item.ticketId}` : "#"}
              >
                <div className="flex flex-row w-full bg-card/80 border-b border-border/60 p-2 justify-between px-6 hover:bg-accent/40">
                  <div className="flex flex-row space-x-2 items-center">
                    <span className="text-xs font-semibold text-foreground">
                      {item.text}
                    </span>
                  </div>
                  <div className="flex flex-row space-x-3 items-center">
                    <Button
                      onClick={(e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        markasread(item.id);
                      }}
                      variant="outline"
                      size="sm"
                    >
                      mark as read
                    </Button>
                    <span className="text-xs text-muted-foreground">
                      {moment(item.createdAt).format("DD/MM/yyyy")}
                    </span>
                  </div>
                </div>
              </Link>
            );
          })
        ) : (
          <div className="min-h-screen flex items-center justify-center">
            <span className="block text-sm font-semibold text-foreground">
              You have no notifications
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
