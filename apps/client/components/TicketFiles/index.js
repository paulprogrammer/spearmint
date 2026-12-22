import React, { useState, useEffect } from "react";
import fileDownload from "js-file-download";
import { TrashIcon, DocumentDownloadIcon } from "@heroicons/react/solid";
import { v2Fetch, v2Json } from "~lib/v2-api";

export default function TicketFiles({ id, uploaded, setUploaded }) {
  const [files, setFiles] = useState([]);

  async function getFiles() {
    const data = await v2Json(`/api/v2/storage/tickets/${id}/files`);
    setFiles(data.items || []);
    setUploaded(false);
  }

  async function deleteFile(file) {
    await v2Json(`/api/v2/storage/files/${file.id}`, {
      method: "DELETE",
    });
    await getFiles();
  }

  async function download(file) {
    const res = await v2Fetch(`/api/v2/storage/files/${file.id}/download`);
    const blob = await res.blob();
    fileDownload(blob, file.filename);
  }

  useEffect(() => {
    getFiles();
  }, [uploaded]);

  return (
    <div>
      <h3 className="text-xl">Ticket Files</h3>
      <div className="flow-root py-4 mx-auto -mt-5">
        {files.length >= 1 ? (
          files.map((file) => {
            return (
              <div className="w-full" key={file.id}>
                <ul>
                  <li>
                    <span>{file.filename}</span>
                    <button
                      onClick={() => download(file)}
                      type="button"
                      className="float-right  border border-transparent rounded-full shadow-sm hover:bg-green-500 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500"
                    >
                      <DocumentDownloadIcon
                        className="h-5 w-5"
                        aria-hidden="true"
                      />
                    </button>
                    <button
                      onClick={() => deleteFile(file)}
                      type="button"
                      className="mr-1 float-right border border-transparent rounded-full shadow-sm text-red-600 hover:bg-red-700 hover:text-white focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500"
                    >
                      <TrashIcon className="h-5 w-5" aria-hidden="true" />
                    </button>
                  </li>
                </ul>
              </div>
            );
          })
        ) : (
          <p>No files attached to the job ... </p>
        )}
      </div>
    </div>
  );
}
