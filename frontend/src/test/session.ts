/** API routes every signed-in page needs. Spread into fakeApi({...signedIn, ...}). */
export const signedIn = {
  "GET /api/auth/status": { setup_needed: false, signed_in: true },
};
