import dynamic from "~lib/dynamic";

const TicketDetails = dynamic(() => import("../../../components/TicketDetails"), {
  ssr: false,
});

export default function PortalTicketByID() {
  return <TicketDetails variant="portal" />;
}

