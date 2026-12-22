import Link from "~lib/router";
import { useEffect, useState } from "react";
import { v2Json } from "~lib/v2-api";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/shadcn/ui/table";

export default function EmailQueues() {
  const [queues, setQueues]: any = useState();

  async function fetchQueues() {
    const res = await v2Json<{ items: any[] }>(`/api/v2/integrations/email-sources`);
    setQueues(res.items || []);
  }

  async function pollSource(id: string) {
    await v2Json(`/api/v2/integrations/email-sources/${id}/poll`, {
      method: "POST",
    });
    await fetchQueues();
  }

  useEffect(() => {
    fetchQueues();
  }, []);

  return (
    <div>
      <main className="flex-1">
        <div className="relative max-w-4xl mx-auto md:px-8 xl:px-0">
          <div className="pt-10 pb-16 divide-y-2">
            <div className="px-4 sm:px-6 md:px-0">
              <h1 className="text-3xl font-extrabold text-gray-900  dark:text-white">
                Email Queues
              </h1>
            </div>
            <div className="px-4 sm:px-6 md:px-0">
              <div className="sm:flex sm:items-center">
                <div className="sm:flex-auto mt-4">
                  <p className="mt-2 text-sm text-gray-700  dark:text-white">
                    A list of the mailboxes you are listening to, these will
                    automatically create tickets and can be accessed down the
                    side navigation.
                  </p>
                </div>
                <div className="mt-4 sm:mt-0 sm:ml-16 sm:flex-none">
                  <Link
                    href="/admin/email-queues/new"
                    className="rounded bg-white px-4 py-2 text-sm font-semibold text-gray-900 shadow-sm ring-1 ring-inset ring-gray-300 hover:bg-gray-50"
                  >
                    New Queue
                  </Link>
                </div>
              </div>
              <div className="-mx-4 mt-8 sm:-mx-0">
                {queues && queues.length > 0 && (
                  <Table className="min-w-full divide-y divide-gray-300">
                    <TableHeader>
                      <TableRow>
                        <TableHead className="py-3.5 pl-4 pr-3 text-left text-sm font-semibold text-gray-900 sm:pl-0">
                          Name
                        </TableHead>
                        <TableHead className="hidden px-3 py-3.5 text-left text-sm font-semibold text-gray-900 lg:table-cell">
                          Email/Username
                        </TableHead>
                        <TableHead className="hidden px-3 py-3.5 text-left text-sm font-semibold text-gray-900 sm:table-cell">
                          Hostname
                        </TableHead>
                        <TableHead className="px-3 py-3.5 text-left text-sm font-semibold text-gray-900">
                          Port
                        </TableHead>
                        <TableHead className="px-3 py-3.5 text-right text-sm font-semibold text-gray-900" />
                      </TableRow>
                    </TableHeader>
                    <TableBody className="divide-y divide-gray-200">
                      {queues.map((item) => (
                        <TableRow key={item.id}>
                          <TableCell className="w-full max-w-0 py-4 pl-4 pr-3 text-sm font-medium text-gray-900 sm:w-auto sm:max-w-none sm:pl-0">
                            {item.name}
                            <dl className="font-normal lg:hidden">
                              <dt className="sr-only">Title</dt>
                              <dd className="mt-1 truncate text-gray-700">
                                {item.username}
                              </dd>
                              <dt className="sr-only sm:hidden">Email</dt>
                              <dd className="mt-1 truncate  sm:hidden">
                                {item.hostname}
                              </dd>
                            </dl>
                          </TableCell>
                          <TableCell className="hidden px-3 py-4 text-sm  lg:table-cell">
                            {item.username}
                          </TableCell>
                          <TableCell className="hidden px-3 py-4 text-sm  sm:table-cell">
                            {item.hostname}
                          </TableCell>
                          <TableCell className="px-3 py-4 text-sm ">
                            {item.tls ? "993" : "110"}
                          </TableCell>
                          <TableCell className="py-4 pl-3 pr-4 text-right text-sm font-medium sm:pr-0">
                            <button
                              type="button"
                              onClick={() => pollSource(item.id)}
                              className="rounded bg-green-600 py-1 px-2 text-sm font-semibold text-white shadow-sm hover:bg-green-500"
                            >
                              Poll Now
                            </button>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </div>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
