import { Amplify } from "aws-amplify";

export const API_ENDPOINT = import.meta.env.VITE_API_ENDPOINT as string;

Amplify.configure({
  Auth: {
    Cognito: {
      userPoolId: import.meta.env.VITE_COGNITO_USER_POOL_ID as string,
      userPoolClientId: import.meta.env.VITE_COGNITO_CLIENT_ID as string,
    },
  },
});
