// The public landing page. The markup is static; startLanding() adds the animation, the 3D computer
// and the live leaderboard once it's on the page.
import { useEffect } from "react";
import { startLanding } from "./effects";

export default function Landing() {
  useEffect(() => {
    startLanding();
  }, []);
  return (
    <>
      <div className="loader" id="loader" aria-hidden="true">
        <div className="ld">
          <div className="ld-row"><b>VYBELAB</b><span className="ld-pct">0%</span></div>
          <div className="ld-bar"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>
          <p className="ld-word">BOOTING ...</p>
        </div>
      </div>

      <nav className="nav" aria-label="Main">
        <div className="nav-l">
          <a href="#top" className="logo" data-go="top" data-transition-scramble data-s=".04" data-hover-scramble>VYBELAB</a>
          <p className="powered" data-transition-scramble data-s=".0125">POWERED BY<br />VYBESCHOOL</p>
        </div>
        <div className="menu" id="menu">
          <button className="menu-tab" id="menuTab" aria-expanded="false" aria-controls="menuList"><span className="burger" aria-hidden="true"><i></i><i></i><i></i></span><span data-transition-scramble data-s=".04">MENU</span></button>
          <div className="menu-list" id="menuList">
            <a href="#top" data-go="top"><span>/ HOME</span><span>00</span></a>
            <a href="#offer" data-go="offer"><span>/ HOW IT WORKS</span><span>01</span></a>
            <a href="#leaderboard" data-go="leaderboard"><span>/ LEADERBOARD</span><span>02</span></a>
            <a href="/login"><span>/ STUDENT LOGIN</span><span>03</span></a>
            <a href="/mentor"><span>/ MENTOR LOGIN</span><span>04</span></a>
            <a href="/admin"><span>/ ADMIN LOGIN</span><span>05</span></a>
          </div>
        </div>
        <div className="nav-r">
          <a href="#offer" className="explore" data-go="offer" data-transition-scramble data-s=".03" data-hover-scramble><span className="lbl">EXPLORE</span> <svg className="ico" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 8h11M9 4l4 4-4 4"/></svg></a>
          <a href="/login" className="login-btn" data-transition-scramble data-s=".03" data-hover-scramble><span>STUDENT<span className="lg"> LOGIN</span></span></a>
          <a href="/admin" className="login-btn admin" data-transition-scramble data-s=".03" data-hover-scramble><span>ADMIN<span className="lg"> LOGIN</span></span></a>
        </div>
      </nav>

      <div className="pill">
        <span className="pill-t" data-transition-scramble data-s=".0125">JOIN THE LAB:</span>
        <a href="#" aria-label="X" data-nolink><svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M17.8 3h3.1l-6.8 7.7L22 21h-6.2l-4.9-6.3L5.3 21H2.2l7.2-8.3L1.8 3h6.4l4.4 5.8zm-1.1 16.2h1.7L7.4 4.7H5.6z"/></svg></a>
        <a href="#" aria-label="Video channel" data-nolink><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="1.5" y="4.5" width="21" height="15" rx="4.5" fill="currentColor"/><path d="M10 8.8l5.2 3.2-5.2 3.2z" fill="#101010"/></svg></a>
        <a href="#" aria-label="Chat server" data-nolink><svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M5 3h14a3 3 0 0 1 3 3v9a3 3 0 0 1-3 3h-8l-5 4v-4H5a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3z"/><circle cx="8.5" cy="10.5" r="1.6" fill="#101010"/><circle cx="15.5" cy="10.5" r="1.6" fill="#101010"/></svg></a>
      </div>

      <div className="cursor" id="cursor" aria-hidden="true"><div className="cwrap" id="cwrap"><div className="bubble" id="bubble"><span className="dot"></span><span className="bt"></span></div></div></div>

      <header className="home-header" id="top">
        <div className="loop" id="loop">
          <video id="loopV" muted loop playsInline autoPlay preload="auto" poster="https://images.higgs.ai/?default=1&amp;output=webp&amp;url=https%3A%2F%2Fd8j0ntlcm91z4.cloudfront.net%2Fuser_38xzZboKViGWJOttwIXH07lWA1P%2Fhf_20261204_052643_7d69d62b-d00e-4d3d-b505-11c8a6880ff8.png&amp;w=1920&amp;q=85" src="https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20261204_052837_d9e45929-36e7-4080-b7ae-1d6e0b3612fc.mp4" />
          <div className="grain"></div>
        </div>
        <div className="boot" id="boot" aria-hidden="true"></div>
        <button className="click" id="clickL" data-cursor-bubble-text="Click to enter" aria-label="Enter the site"></button>
        <h1 className="hl" id="hl" data-transition-scramble data-s=".075"><span className="hl-l">SUBMIT</span> <span className="hl-l">LEVEL UP</span></h1>
        <p className="corner" id="corner" data-transition-scramble data-s=".0125">THE ASSIGNMENT LAB OF VYBESCHOOL.<br />UPLOAD YOUR WORK, GET MENTOR<br />GRADES AND CLIMB THE LEADERBOARD.</p>
        <a href="#" className="skip" id="skipA" data-transition-scramble data-s=".03" data-hover-scramble>SKIP INTRO <svg className="ico" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 8h11M9 4l4 4-4 4"/></svg></a>
        <div className="hair" id="hair"></div>
        <div className="dive" id="dive">
          <video id="diveV" muted playsInline preload="auto" src="https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20261204_052900_326755b7-0208-470f-a280-cf6feb400b92.mp4" />
          <video id="retV" muted playsInline preload="auto" src="https://d2ol7oe51mr4n9.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/84e0f229-61cf-4457-a722-5f6e53f55f9d.mp4" />
          <div className="shade" id="shade"></div>
        </div>
      </header>

      <main>
        <div className="stage-wrap">
          <div className="stage" id="stage">
            <div className="crt-bg"></div>
            <div className="flick"></div>
            <div className="scene" id="scene"><canvas id="gl" aria-label="3D retro computer"></canvas></div>
            <div className="about" id="about">
              <p className="about-t" id="aboutT" data-dec><b>VYBELAB</b> <svg className="ico" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 8h11M9 4l4 4-4 4"/></svg> TURNS EVERY <svg className="px" viewBox="0 0 8 8" shapeRendering="crispEdges" aria-hidden="true"><path fill="currentColor" d="M0 0h8v1H0zM0 7h8v1H0zM0 1h1v6H0zM7 1h1v6H7zM2 2h1v1H2zM5 2h1v1H5zM2 5h4v1H2z"/></svg> ASSIGNMENT <svg className="ico" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 8h11M9 4l4 4-4 4"/></svg> INTO MENTOR FEEDBACK, A GRADE AND A RANK.</p>
            </div>
            <div className="track" id="track"><div className="track-in" id="trackIn"></div></div>
          </div>

          <div className="stage-scroll">
            <div className="spacer"></div>
            <div className="how" id="offer">
              <article className="panel">
                <p className="p-lbl" data-dec data-s=".0125">/ HOW IT WORKS</p>
                <div className="p-rule"><span className="sl" aria-hidden="true"><i className="f"></i><i></i><i></i><i></i></span></div>
                <button className="p-down" data-next="1">SCROLL DOWN <svg className="ico" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2v11M4 9l4 4 4-4"/></svg></button>
                <div className="p-r2"></div>
                <div className="p-grid"><span className="p-num">01</span><div><h2 className="p-word" data-dec data-s=".1">SHIP</h2><p className="p-copy" data-dec data-s=".0125">UPLOAD YOUR ASSIGNMENT: REPO,<br />FIGMA, DEMO VIDEO OR LIVE LINK.</p></div></div>
              </article>
              <article className="panel">
                <p className="p-lbl" data-dec data-s=".0125">/ HOW IT WORKS</p>
                <div className="p-rule"><span className="sl" aria-hidden="true"><i className="f"></i><i className="f"></i><i></i><i></i></span></div>
                <button className="p-down" data-next="2">SCROLL DOWN <svg className="ico" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2v11M4 9l4 4 4-4"/></svg></button>
                <div className="p-r2"></div>
                <div className="p-grid"><span className="p-num">02</span><div><h2 className="p-word" data-dec data-s=".1">EVAL</h2><p className="p-copy" data-dec data-s=".0125">A MENTOR RUNS YOUR WORK AND<br />LEAVES LINE-BY-LINE FEEDBACK.</p></div></div>
              </article>
              <article className="panel">
                <p className="p-lbl" data-dec data-s=".0125">/ HOW IT WORKS</p>
                <div className="p-rule"><span className="sl" aria-hidden="true"><i className="f"></i><i className="f"></i><i className="f"></i><i></i></span></div>
                <button className="p-down" data-next="3">SCROLL DOWN <svg className="ico" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2v11M4 9l4 4 4-4"/></svg></button>
                <div className="p-r2"></div>
                <div className="p-grid"><span className="p-num">03</span><div><h2 className="p-word" data-dec data-s=".1">A+</h2><p className="p-copy" data-dec data-s=".0125">EVERY SUBMISSION GETS A GRADE<br />FROM A+ TO F AND A SCORE OUT OF 100.</p></div></div>
              </article>
              <article className="panel">
                <p className="p-lbl" data-dec data-s=".0125">/ HOW IT WORKS</p>
                <div className="p-rule"><span className="sl" aria-hidden="true"><i className="f"></i><i className="f"></i><i className="f"></i><i className="f"></i></span></div>
                <button className="p-down" data-next="4">SCROLL DOWN <svg className="ico" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2v11M4 9l4 4 4-4"/></svg></button>
                <div className="p-r2"></div>
                <div className="p-grid"><span className="p-num">04</span><div><h2 className="p-word" data-dec data-s=".1">#1</h2><p className="p-copy" data-dec data-s=".0125">SCORES ADD UP EVERY WEEK. THE<br />BEST BUILDERS TOP THE LEADERBOARD.</p></div></div>
              </article>
            </div>
          </div>
        </div>

        <section className="lb" id="leaderboard">
          <h2 className="lb-h" id="lbH" data-dec data-s=".06">LEADERBOARD</h2>
          <p className="lb-sub" id="lbSub" data-dec data-s=".0125">TOP 10 &middot; UPDATED AFTER EVERY MENTOR REVIEW</p>
          <div className="lb-bar-top">
            <div className="lb-tabs" role="group" aria-label="Leaderboard period"><button id="lbWeek" aria-pressed="true">THIS WEEK</button><button id="lbAll" aria-pressed="false">ALL TIME</button></div>
            <div className="lb-scale" aria-label="Grade scale"><span><b>A+</b>97&ndash;100</span><span><b>A</b>93&ndash;96</span><span><b>A&minus;</b>90&ndash;92</span><span><b>B</b>80&ndash;89</span><span><b>C</b>70&ndash;79</span><span><b>D</b>60&ndash;69</span><span><b>F</b>&lt;60</span></div>
          </div>
          <div className="lb-t" id="lbT" role="table" aria-label="Leaderboard"></div>
          <p className="lb-note">SAMPLE DATA. SCORE = AVERAGE MENTOR GRADE ACROSS GRADED ASSIGNMENTS.</p>
        </section>

      </main>
    </>
  );
}
