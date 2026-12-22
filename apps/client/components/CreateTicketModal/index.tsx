import { Dialog, DialogBackdrop, Transition } from "@headlessui/react";
import { XMarkIcon } from "@heroicons/react/24/outline";
import { getSessionToken } from "~lib/v2-api";
import useTranslation from "~lib/i18n";
import { useRouter } from "~lib/router";
import { Fragment, useEffect, useRef, useState } from "react";
import { useUser } from "../../store/session";

import { toast } from "@/shadcn/hooks/use-toast";
import { useSidebar } from "@/shadcn/ui/sidebar";
import { Button } from "@/shadcn/ui/button";
import { Input } from "@/shadcn/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/shadcn/ui/select";
import { LoaderCircle, Paperclip } from "lucide-react";
import dynamic from "~lib/dynamic";

const Editor = dynamic(() => import("../BlockEditor"), { ssr: false });

const type = [
  { id: 5, name: "Incident" },
  { id: 1, name: "Service" },
  { id: 2, name: "Feature" },
  { id: 3, name: "Bug" },
  { id: 4, name: "Maintenance" },
  { id: 6, name: "Access" },
  { id: 8, name: "Feedback" },
];

const pri = [
  { id: 7, name: "Low" },
  { id: 8, name: "Medium" },
  { id: 9, name: "High" },
];

export default function CreateTicketModal({ keypress, setKeyPressDown }) {
  const { t, lang } = useTranslation("peppermint");
  const [open, setOpen] = useState(false);

  const router = useRouter();

  const token = getSessionToken();

  const { user } = useUser();
  const { state } = useSidebar();

  const [name, setName] = useState("");
  const [companyId, setCompanyId] = useState<string>("");
  const [engineerId, setEngineerId] = useState<string>("");
  const [email, setEmail] = useState("");
  const [issue, setIssue] = useState<any>();
  const [title, setTitle] = useState("");
  const [priority, setPriority] = useState(pri[1]?.name ?? "Medium");
  const [options, setOptions] = useState<any>();
  const [users, setUsers] = useState<any>();
  const [selectedType, setSelectedType] = useState<string>(
    type[3]?.name ?? ""
  );

  const [files, setFiles] = useState<File[]>([]);
  const [isUploading, setIsUploading] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const fetchClients = async () => {
    await fetch(`/api/v2/tenancy/clients`, {
      method: "GET",
      credentials: "include",
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    })
      .then((res) => res.json())
      .then((res) => {
        if (res) {
          setOptions(res.items || []);
        }
      });
  };

  async function fetchUsers() {
    try {
      await fetch(`/api/v2/identity/users`, {
        method: "GET",
        credentials: "include",
        headers: {
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
      })
        .then((res) => res.json())
        .then((res) => {
          if (res) {
            setUsers(res.items || []);
          }
        });
    } catch (error) {
      console.log(error);
    }
  }

  const onAddFiles = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files) return;
    const incoming = Array.from(e.target.files);
    const maxBytes = 10 * 1024 * 1024;

    const accepted: File[] = [];
    for (const file of incoming) {
      const isVideo =
        typeof file.type === "string" && file.type.startsWith("video/");
      if (!isVideo && file.size > maxBytes) {
        const sizeMB = (file.size / (1024 * 1024)).toFixed(1);
        toast({
          variant: "destructive",
          title: "File too large",
          description: `"${file.name}" is ${sizeMB} MB. Maximum file size is 10 MB.`,
        });
        continue;
      }
      accepted.push(file);
    }

    if (accepted.length === 0) {
      e.target.value = "";
      return;
    }

    setFiles((prev) => [...prev, ...accepted]);
    e.target.value = "";
  };

  const removeFile = (idx: number) => {
    setFiles((prev) => prev.filter((_, i) => i !== idx));
  };

  async function uploadAttachments(ticketId: string) {
    if (!files.length) return;
    if (!token) return;

    setIsUploading(true);
    try {
      for (const file of files) {
        const formData = new FormData();
        formData.append("file", file);
        const res = await fetch(
          `/api/v2/storage/tickets/${encodeURIComponent(ticketId)}/files`,
          {
            method: "POST",
            credentials: "include",
            body: formData,
            headers: {
              ...(token ? { Authorization: `Bearer ${token}` } : {}),
            },
          }
        );
        if (!res.ok) continue;
      }
      setFiles([]);
    } finally {
      setIsUploading(false);
    }
  }

  async function createTicket() {
    const trimmedTitle = title.trim();
    const trimmedDetail = String(issue || "").trim();
    const trimmedEmail = email.trim();
    const trimmedName = name.trim();

    if (!trimmedTitle || !trimmedDetail || !trimmedEmail || !trimmedName) {
      toast({
        variant: "destructive",
        title: "Missing information",
        description: "Name, email, title and description are required.",
      });
      return;
    }

    if (!trimmedEmail.includes("@")) {
      toast({
        variant: "destructive",
        title: "Invalid email",
        description: "Please enter a valid email address.",
      });
      return;
    }

    const v2Priority =
      (priority || "normal").toLowerCase() === "medium"
        ? "normal"
        : (priority || "normal").toLowerCase();
    const isPortal = Boolean(user?.external_user);
    const body = isPortal
      ? {
          title: trimmedTitle,
          detail: issue,
          priority: v2Priority,
          businessUnitId: companyId || undefined,
        }
      : {
          requesterName: trimmedName,
          requesterEmail: trimmedEmail,
          title: trimmedTitle,
          detail: issue,
          priority: v2Priority,
          businessUnitId: companyId || undefined,
          assignedToId: engineerId || undefined,
        };

    const response = await fetch(
      isPortal ? `/api/v2/tickets/portal` : `/api/v2/tickets`,
      {
        method: "POST",
        credentials: "include",
        headers: {
          "content-type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify(body),
      }
    );
    const res = await response.json().catch(() => ({}));

    if (response.ok && res.id) {
      await uploadAttachments(res.id);
      toast({
        variant: "default",
        title: "Success",
        description: "Ticket created successfully",
      });
      router.push(isPortal ? "/portal/issues/open" : "/issues");
    } else {
      toast({
        variant: "destructive",
        title: `Error`,
        description: res.detail || res.title || "Failed to create ticket",
      });
    }
  }

  function checkPress() {
    if (keypress) {
      setOpen(true);
      setKeyPressDown(false);
    }
  }

  useEffect(() => {
    fetchClients();
    fetchUsers();
  }, []);

  useEffect(() => checkPress(), [keypress]);

  const [hideKeyboardShortcuts, setHideKeyboardShortcuts] = useState(false);
  const [hideName, setHideName] = useState(false);
  const [hideEmail, setHideEmail] = useState(false);

  useEffect(() => {
    const loadFlags = () => {
      const savedFlags = localStorage.getItem("featureFlags");
      if (savedFlags) {
        const flags = JSON.parse(savedFlags);
        const hideShortcuts = flags.find(
          (f: any) => f.name === "Hide Keyboard Shortcuts"
        )?.enabled;

        const hideName = flags.find(
          (f: any) => f.name === "Hide Name in Create"
        )?.enabled;

        const hideEmail = flags.find(
          (f: any) => f.name === "Hide Email in Create"
        )?.enabled;

        setHideKeyboardShortcuts(hideShortcuts || false);
        setHideName(hideName || false);
        setHideEmail(hideEmail || false);
      }
    };

    loadFlags();

    if (user && user.external_user) {
      // For client portal users, always hide name/email
      setHideName(true);
      setHideEmail(true);
      // Pre-fill from user so backend still receives values
      setName(user.name || "");
      setEmail(user.email || "");
    }
    window.addEventListener("storage", loadFlags);
    return () => window.removeEventListener("storage", loadFlags);
  }, []);

  return (
    <>
      <Transition.Root show={open} as={Fragment}>
        <Dialog as="div" className="fixed z-10 inset-0" onClose={setOpen}>
          <div className="flex items-end justify-center min-h-screen align-middle pt-4 mx-4 md:mx-12 text-center -mt-[50%] sm:-mt-0 sm:block sm:p-0">
            <Transition.Child
              as={Fragment}
              enter="ease-out duration-300"
              enterFrom="opacity-0"
              enterTo="opacity-100"
              leave="ease-in duration-200"
              leaveFrom="opacity-100"
              leaveTo="opacity-0"
            >
              <DialogBackdrop className="fixed inset-0 z-40 bg-gray-500 bg-opacity-75 transition-opacity" />
            </Transition.Child>

            {/* This element is to trick the browser into centering the modal contents. */}
            <span
              className="hidden sm:inline-block sm:align-middle sm:h-screen"
              aria-hidden="true"
            >
              &#8203;
            </span>
            <Transition.Child
              as={Fragment}
              enter="ease-out duration-300"
              enterFrom="opacity-0 translate-y-4 sm:translate-y-0 sm:scale-95"
              enterTo="opacity-100 translate-y-0 sm:scale-100"
              leave="ease-in duration-200"
              leaveFrom="opacity-100 translate-y-0 sm:scale-100"
              leaveTo="opacity-0 translate-y-4 sm:translate-y-0 sm:scale-95"
            >
              <div className="relative z-50 inline-block bg-background rounded-lg p-6 text-left shadow-xl transform transition-all sm:my-8 align-middle md:max-w-3xl w-full ">
                <div className="flex flex-row w-full align-middle">
                  <span className="text-md pb-2 font-semibold text-sm">
                    New Issue
                  </span>

                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="ml-auto mb-1.5"
                    onClick={() => setOpen(false)}
                  >
                    <span className="sr-only">Close</span>
                    <XMarkIcon className="h-5 w-5" aria-hidden="true" />
                  </Button>
                </div>
                <Input
                  type="text"
                  name="title"
                  placeholder="Issue title"
                  maxLength={64}
                  onChange={(e) => setTitle(e.target.value)}
                  className="w-full border-border/70 bg-background/60 text-lg font-semibold"
                />

                <div className="mt-3 space-y-3">
                  {!hideName && (
                    <Input
                      type="text"
                      id="name"
                      placeholder={t("ticket_name_here")}
                      name="name"
                      onChange={(e) => setName(e.target.value)}
                      className="w-full border-border/70 bg-background/60"
                    />
                  )}

                  {!hideEmail && (
                    <Input
                      type="text"
                      name="email"
                      placeholder={t("ticket_email_here")}
                      onChange={(e) => setEmail(e.target.value)}
                      className="w-full border-border/70 bg-background/60"
                    />
                  )}

                  <div className="pt-1">
                    <Editor setIssue={setIssue} />
                  </div>

                  <div className="flex flex-col gap-3 pt-2">
                    <div className="flex flex-row gap-3">
                      <Select
                        value={priority}
                        onValueChange={setPriority}
                      >
                        <SelectTrigger className="min-w-[140px] bg-background/60">
                          <SelectValue placeholder="Priority" />
                        </SelectTrigger>
                        <SelectContent>
                          {pri.map((item) => (
                            <SelectItem key={item.id} value={item.name}>
                              {item.name}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>

                    <div className="flex flex-col gap-2">
                      <div className="flex items-center gap-2">
                        <input
                          type="file"
                          className="hidden"
                          id="create-ticket-attachments"
                          multiple
                          onChange={onAddFiles}
                          disabled={isUploading}
                          ref={fileInputRef}
                        />
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={isUploading}
                          className="gap-2"
                          onClick={() => fileInputRef.current?.click()}
                        >
                          {isUploading ? (
                            <LoaderCircle className="h-4 w-4 animate-spin" />
                          ) : (
                            <Paperclip className="h-4 w-4" />
                          )}
                          Add files
                        </Button>
                        <span className="text-xs text-muted-foreground">
                          Files upload after ticket is created.
                        </span>
                      </div>
                      {files.length > 0 && (
                        <div className="flex flex-col gap-1">
                          {files.map((f, idx) => (
                            <div
                              key={`${f.name}-${idx}`}
                              className="flex items-center justify-between rounded-md border border-border/60 bg-background/60 px-3 py-1.5 text-xs"
                            >
                              <span className="truncate">{f.name}</span>
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                onClick={() => removeFile(idx)}
                                disabled={isUploading}
                                aria-label="Remove file"
                              >
                                ×
                              </Button>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-row space-x-4 pb-2">
                    {!user.external_user && (
                      <>
                        <Select
                          value={companyId || "unassigned"}
                          onValueChange={(value) =>
                            setCompanyId(value === "unassigned" ? "" : value)
                          }
                        >
                          <SelectTrigger className="min-w-[200px] bg-background/60">
                            <SelectValue
                              placeholder="Select Business Unit"
                            />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="unassigned">
                              Unassigned
                            </SelectItem>
                            {(options || []).flatMap((client: any) =>
                              (client.businessUnits || [])
                                .filter((bu: any) => bu.active !== false)
                                .map((bu: any) => (
                                  <SelectItem key={bu.id} value={bu.id}>
                                    {client.name} / {bu.name}
                                  </SelectItem>
                                ))
                            )}
                          </SelectContent>
                        </Select>

                        <Select
                          value={engineerId || "unassigned"}
                          onValueChange={(value) =>
                            setEngineerId(value === "unassigned" ? "" : value)
                          }
                        >
                          <SelectTrigger className="min-w-[172px] bg-background/60">
                            <SelectValue
                              placeholder={t("select_an_engineer")}
                            />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="unassigned">
                              Unassigned
                            </SelectItem>
                            {users?.map((user: any) => (
                              <SelectItem key={user.id} value={user.id}>
                                {user.name}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>

                        <Select
                          value={selectedType}
                          onValueChange={setSelectedType}
                        >
                          <SelectTrigger className="min-w-[172px] bg-background/60">
                            <SelectValue placeholder="Select type" />
                          </SelectTrigger>
                          <SelectContent>
                            {type.map((item) => (
                              <SelectItem key={item.id} value={item.name}>
                                {item.name}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </>
                    )}
                  </div>

                  <div className="border-t border-border/60 ">
                    <div className="mt-2 float-right">
                      <Button
                        onClick={() => {
                          setOpen(false);
                          createTicket();
                        }}
                        type="button"
                      >
                        Create Ticket
                      </Button>
                    </div>
                  </div>
                </div>
              </div>
            </Transition.Child>
          </div>
        </Dialog>
      </Transition.Root>
    </>
  );
}
