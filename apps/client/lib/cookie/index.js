// FILE TO PERFORM SEVERAL FUNCTIONS RELATED TO COOKIES
// =============================================================================
// 
// Check if cookie exists
// Check if cookie is valid
// Revalidate cookie if expired
// return true or false
// function to return session token 

import { getSessionToken } from "~lib/v2-api";


export const checkCookieExists = () => {

    const access = getSessionToken(); 

}