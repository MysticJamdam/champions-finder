import { Route, Routes } from "react-router-dom";
import { SearchPage } from "./pages/SearchPage";
import { TeamPage } from "./pages/TeamPage";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<SearchPage />} />
      <Route path="/team/:id" element={<TeamPage />} />
    </Routes>
  );
}
