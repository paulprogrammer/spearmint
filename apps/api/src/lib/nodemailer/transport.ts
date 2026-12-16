import { prisma } from "../../prisma";

const nodemailer = require("nodemailer");

export async function createTransportProvider() {
  const provider = await prisma.email.findFirst({});

  if (!provider) {
    throw new Error("No email provider configured.");
  }

  if (provider?.serviceType === "gmail") {
    return nodemailer.createTransport({
      service: "gmail",
      host: "smtp.gmail.com",
      port: 465,
      secure: true,
      auth: {
        type: "OAuth2",
        user: provider?.user,
        clientId: provider?.clientId,
        clientSecret: provider?.clientSecret,
        refreshToken: provider?.refreshToken,
        accessToken: provider?.accessToken,
        expiresIn: provider?.expiresIn,
      },
    });
  } else if (provider?.serviceType === "microsoft") {
    throw new Error(
      "Microsoft OAuth2 SMTP provider is not supported in this build."
    );
  } else if (provider?.serviceType === "other") {
    // Username/password configuration
    return nodemailer.createTransport({
      host: provider.host,
      port: provider?.port,
      secure: provider?.port === "465" ? true : false, // true for 465, false for other ports
      auth: {
        user: provider?.user,
        pass: provider?.pass,
      },
    });
  } else {
    throw new Error("No valid authentication method configured.");
  }
}
