# Geometry of a lunar graze

## The station prediction

For each instrument, Grazetrace predicts when lunar terrain intercepts light from a point star. The calendar locates a regional graze and Scout helps place instruments. The field-sheet UTCs come from a separate calculation at each aperture.

1. **Place the star and the aperture.** Propagate the project’s stellar solution from its catalogue epoch to the event. With a distance, apply space motion and observer parallax; a direction-only solution uses angular proper motion. Transform the WGS84 instrument position and ellipsoidal height at reception using IERS Earth rotation and polar motion. [Ray and station calculation](../grazetrace/geometry.py)
2. **Trace the incoming light.** Use JPL DE440s for the Earth, Sun and Moon. Evaluate the lunar centre and orientation at light passage. Apply first-order gravitational deflection of starlight by the Sun and the lateral displacement of the ray through a standard atmosphere, scaled to the project’s pressure reading when supplied. The model uses one passage epoch across ridge depths. [Frames, epochs and light deflection](#position-direction-and-epoch)
3. **Find the blocking ridge.** At each sampled UTC, rotate the ray into the DEM’s lunar mean-Earth frame. Search the interpolated terrain through depth for the largest projected radius at that limb angle. The project identifies the terrain actually used, including a coarse global grid when selected. The field-resolution polar products use bilinear heights on their native grid. [Terrain reconstruction and search](#from-terrain-to-the-edge-of-the-shadow)
4. **Time the crossing.** Subtract skyline radius from ray radius. The solver interpolates clearance linearly between time samples; negative clearance gives a dark interval. An interval already dark at a scan boundary is marked clipped. A complete flash can fall between samples. These are geometric contacts. Diffraction, a stellar companion and camera exposure can change what an observer records. [Contact solver](../grazetrace/shadow.py) · [Timing sensitivity](#contact-timing-and-observed-topography) · [Optical limits](#illumination-and-the-recorded-signal)

Report a ray shift in outward and clockwise metres at a named aperture and UTC. For the terrain, compare radial skyline heights at the same limb angle and view. A timing shift in seconds describes a particular crossing: translating the ray changes its clearance according to the local ridge slope, and the crossing rate sets the time response. A shallow flash can disappear altogether. [Ray displacement](#reading-a-ray-displacement) · [Tracing the inputs of an issued prediction](data-acquisition.md#tracing-an-issued-prediction)

## Mean-limb geometry

The **mean-limb graze limit** joins instrument positions on Earth, at the adopted height, where the stellar ray is tangent to the lunar reference sphere at closest approach. The instant of closest approach at each point on the limit is **central graze**. A **transect** is a local line across that track. On the planning diagram a station at signed distance \(x\) along the transect follows the horizontal line \(x=\mathrm{const}\). Its crossings of the terrain shadow boundary give the estimated disappearance and reappearance times.

## Position, direction and epoch

| Quantity | Convention |
|---|---|
| Station \(O(t)\) | Position of the instrument at reception. Start with geodetic longitude east, latitude and ellipsoidal height. Earth orientation transforms the terrestrial site into celestial coordinates. |
| Lunar centre \(M(t_m)\) | Geometric barycentric ephemeris position at lunar passage time. Cartesian axes aligned with ICRF. |
| Stellar ray \(s\) | Unit coordinate vector from the observer toward the star. Propagate the catalogue position and velocity to the event, then subtract the observer position before normalizing. This includes annual parallax. |
| Lunar orientation \(B(t_m)\) | Rotation from the DEM's body-fixed Cartesian coordinates into celestial axes. For the LOLA mean-Earth DE421 products, the DE440 realization used here is MOON_ME_DE440_ME421. |
| Times | UTC labels refer to reception. UT1 drives Earth rotation. The ephemeris uses TDB seconds from J2000. All vectors in an equation use the same length unit. Station offsets and terrain results in the diagram use metres. |

Earth orientation includes precession, nutation, daily rotation and polar motion. The GCRS station offset plus the barycentric Earth position is the planner's approximation to a barycentric site. Lunar orbital motion enters through \(M\), rotation and physical libration through \(B\), and viewing libration through the relative directions. [IERS terrestrial-to-celestial transformation](https://iers-conventions.obspm.fr/content/chapter5/icc5.pdf) · [NAIF lunar frame definitions](https://naif.jpl.nasa.gov/pub/naif/generic_kernels/fk/satellites/moon_de440_250416.tf)

In straight-ray vacuum geometry the photon received at \(t\) crossed the point \(O(t)+\ell s\) at \(t_\ell=t-\ell/c\). For a filled lunar body \(K\) in its own frame, occultation requires some \(\ell>0\) satisfying

\[
 B(t_\ell)^T\{O(t)+\ell s-M(t_\ell)\}\in K .
\]

The planning model evaluates the whole body at the centre-retarded epoch \(t_m\), given by \(c(t-t_m)=|M(t_m)-O(t)|\). A residual passage-time error \(\delta t\) moves a material point by at most \((\sup|v_M|+R_{\max}\sup|\omega_M|)|\delta t|\) before projection. The velocities in this bound are barycentric. Using the same coordinate-ray convention for the star and Moon preserves alignment under a common observer aberration transformation. Differential gravitational bending, the GCRS-to-barycentric site approximation, and atmospheric ray displacement enter the physical error budget separately. [NAIF reception corrections](https://naif.jpl.nasa.gov/pub/naif/toolkit_docs/C/req/abcorr.html) · [Young on lateral atmospheric displacement](https://www.sciencedirect.com/science/article/pii/S0924271699000301)

For a contributing ridge a signed distance \(l-D\) beyond the centre passage plane, uniform lunar translation replaces the relative ray direction by \(s+v_M/c\) to first order, before normalization. Project the anchor \(O+Ds-M(t_m)\) perpendicular to this direction. The nominal solver uses the centre passage epoch for all ridge depths. [Paint Rock sensitivity check](../benchmarks/observations.md#spica)

### Which bending changes a contact?

At a geometric contact the star and the adjacent limb share a ray into the aperture. A telescope rotation, observer aberration or common refraction of that direction preserves their coincidence. The recording measures flux against reception time. Back-tracing the stellar ray through the atmosphere selects its path above the air. Relative to the vacuum ray through the same aperture, this path is displaced toward the projected zenith. A timing shift can result even with perfect telescope tracking. One contact alone cannot separate that shift from a stellar-position or skyline error. [Lateral atmospheric displacement](https://arxiv.org/abs/2203.03459)

Solar gravity acts upstream of the limb as well. Let \(s_0\) be the undeflected direction toward a distant star, and write the Sun-to-ray vector as \(b+zs_0\), with \(b\perp s_0\) and \(r^2=|b|^2+z^2\). For a static solar monopole, \(g=2GM_\odot/c^2\). Outside the solar limb the first-order stellar tangent changes by \(\delta s=g\,b(1-z/r)/|b|^2\), away from the projected Sun. This tangent includes the bending accumulated from the distant star to the evaluation point. The intercept correction for a fixed aperture is the integral of this tangent correction over the aperture-to-limb distance \(D\). Grazetrace uses \(D\,\delta s\) at the segment midpoint. Since \(\delta s''=3g b z/r^5\), its midpoint integration error is bounded by \(g(D/r_{\min})^3/16\), a few micrometres near 1 au. This bound concerns quadrature of the static first-order term only. At solar quadrature the term itself is about 7.6 m at mean lunar distance. Applying the distant-star rotation separately to the finite-distance lunar ephemeris would remove this physical offset. [ERFA distant-star solar deflection](https://github.com/liberfa/erfa/blob/master/src/ldsun.c)

### Reading a ray displacement

Hold the aperture, reception time, stellar catalogue solution and lunar ephemeris fixed. With $s$ the solar-corrected starward direction, $P_s v=v-(v\cdot s)s$ projects onto the plane perpendicular to the ray. The vacuum ray through the aperture crosses the plane through the lunar centre at $p_v=P_s(O-M)$. The atmospheric displacement $d$ gives the corrected intercept $p=p_v+d$. Both intercepts are Moon-centred lengths on the same celestial axes. Telescope pointing is expressed separately in local altitude and azimuth.

Use the local unit vectors $n=p/|p|$ (outward) and $q=s\times n$ (clockwise). Looking starward with celestial north up and east left, $q$ points right at the top of the limb. Thus a displacement $d$ has components $d\cdot n$ outward and $d\cdot q$ clockwise. Position angle increases eastward from celestial north, counterclockwise in this view. The report’s along-scan axis instead increases with reception time and can run either way around the limb.

This distinction affects contact predictions. Write clearance as $C=r-L(\theta,t)$, where $r=|p|$, $L$ is the station skyline radius, and $\theta$ increases clockwise in radians. To first order, translating the ray at fixed direction gives $\delta C=d\cdot n-(\partial L/\partial\theta)(d\cdot q)/r$. A simple crossing shifts by $-\delta C/\dot C$. The tangential displacement therefore matters on a sloping ridge. At a change of winning ridge or near a tangency, compare the recomputed sequence directly.

The field sheet and prediction JSON give ray corrections as **adopted minus baseline** at the selected station’s closest approach. Each pair in `ray_shifts_m` gives outward and clockwise metres in the adopted plane. For another starward direction $u$, the intersection measured from the aperture is $u[(M-O)\cdot s]/(u\cdot s)$. Moving the reference centre from reception to lunar passage changes the ray’s Moon-relative position by $P_s(M_{\rm reception}-M_{\rm passage})$. A ground offset instead measures a station or track displacement on Earth and uses its named terrestrial axis.

For matched contacts a model time shift is corrected UTC minus baseline UTC. An observation residual is observed UTC minus calculated UTC, positive when the observation is later. At an observed contact the height residual is ray minus predicted skyline, positive when the model puts the star in the clear.

## The shared silhouette

At closest approach from the campaign's WGS84 origin, the report gives the target star's propagated topocentric astrometric RA and Dec on ICRF axes and its airless altitude and azimuth. The lunar terrain map origin is the radial direction from the lunar centre to the nearest point of the modelled stellar ray, expressed as latitude and east-positive longitude on the mean-Earth reference sphere. The solar cusp angle, illuminated-surface separation and atmosphere diagnostic use the selected station at its own closest approach. Each disappearance or reappearance has its own time and terrain crest.

Freeze the body at \(t_m\) and take parallel stellar rays. Rotate the solid lunar body \(K\) onto celestial axes with \(B\), then project it into the same plane as the ray intercept. Since the Moon lies ahead of the observer, the ray meets the body exactly when

\[
 p\in S,\qquad S=\{P_s B y:y\in K\}.
\]

In lunar coordinates the projected body is \(P_u K\), where \(u=B(t_m)^Ts\). Stations with the same body-fixed starward direction therefore share the entire silhouette, up to a change of plotting basis. Translating an aperture changes its ray intercept. When two stations reach the same axis angle at different times, lunar rotation generally gives them different \(u\). Foreshortening then depends on crest depth, and a different ridge can form the envelope. A single 2-D outline omits the depths and hidden terrain needed to reconstruct that new view. Differential passage time and the finite-distance stellar direction also enter \(u\). For baseline \(b\) and stellar distance \(d_\star\), differential stellar parallax displaces the ray by order \(Db/d_\star\) at lunar range \(D\).

A sky image uses perspective. In lunar coordinates \(o=B^T(O-M)\), a smooth surface point \(y\) with normal \(n\) lies on a candidate apparent contour when \(n\cdot(y-o)=0\). For a sphere this gives \(y\cdot o=R^2\) and apparent angular radius \(\arcsin(R/|o|)\). The same sphere projects into the stellar shadow plane as a disk of radius \(R\).

On the station limb plot the stellar ray defines zero height. The reference sphere therefore traces \(R_0-|p(t)|\). Subtracting this curve from the skyline gives the projected relief above the sphere. The terrain map locates the crest attaining the skyline at each sampled time. Its depth can jump when two ridges exchange dominance. Each map stroke spans one time cell at its sampled depth angle, with a separate stroke for the next winner.

### Combining stations on a limb profile

For each timed disappearance or reappearance, compute the station's projected ray \(p_i(t)\) at the recorded reception time. Plot its unwrapped angle around the limb against \(h_i=|p_i|-R_0\), height relative to the reference sphere. The **axis angle** runs eastward from projected lunar north. The **position angle** uses celestial north as its origin. Both coordinates come from the ray geometry alone. The point-star contact condition predicts \(h_i=L_i(t,\alpha_i)-R_0\). This gives an independent observed outline point even where the DEM misses a peak. Its line-of-sight depth requires terrain information. Historical reductions similarly plot observed points against limb angle and mean-limb height. [Sōma and Kato, limb profiles from RGO observations](https://www.nao.ac.jp/contents/about-naoj/reports/publications-naoj/6-4-1.pdf)

The same axes serve planning: draw each station's ray track and mark its predicted contacts. Coverage in angle and height distinguishes stations that sample different flanks from stations that repeat a crossing. A single reference silhouette can illustrate the tracks when its change over the event is small. Check this by comparing the reference and contact-epoch model edges **at the same angle** against the vertical resolution of interest. For observations, preserve the station and D/R identity of each point. A timing error moves it along its own track, with displacement \((\dot\alpha_i,\dot h_i)\,\delta t\); a shared catalogue error moves multiple contacts coherently. Connecting successive observed points would assume a terrain shape between crossings.

Historical profiles can use fitted coordinates. Morrison plotted each contact at its observed UTC, then fitted offsets in both axis angle and height against Watts’ charts. When comparing such an overlay, record which axes were shifted, the direction and units, and whether the shifts were fitted or adopted. The residual at the original UTC measures absolute agreement; a residual after alignment measures agreement in shape. [Morrison (1970), §2.2 and Figs. 3–4](https://doi.org/10.1093/mnras/149.1.81)

## From terrain to the edge of the shadow

Model a DEM as a solid radial body, filled from the centre to radius \(r(q)\) in unit direction \(q\). Projection preserves radial segments. Each projected meridian consequently fills all radii from zero to one outer value, including in sectors with a concave outline. Let \(e_\alpha\) be the sky-plane unit vector at the chosen limb angle. For a station ray it is simply \(p/|p|\). The surface directions along the corresponding depth meridian and its outer projected radius are

\[
 q(\beta)=B^T(e_\alpha\cos\beta+s\sin\beta),\qquad
 L(\alpha)=\max_{-\pi/2\le\beta\le\pi/2} r(q(\beta))\cos\beta .
\]

The winning point's signed depth is \(d=r(q)\sin\beta\), positive toward the star. Equal projected radii can come from different depths. The observed contact constrains the projected envelope. Identifying a three-dimensional ridge requires additional geometry.

The station solver needs one maximum across the entire depth meridian. The polar grid partitions a batch of meridians at block edges, then partitions each surviving interval at its native cell edges. Each interval carries its originating ray index through both steps. Bounds and attained maxima apply separately to each ray.

A verified inner radius \(r_{\min}\) and upper surface radius \(r_{\max}\) limit the depth scan. Every winning point projects to at least \(r_{\min}\), so \(|\beta|\le\arccos(r_{\min}/r_{\max})\). Minima and maxima of a complete DEM provide these bounds for its reconstructed surface. Physical bounds include uncertainty in terrain height and registration.

### Pixel footprints and interpolation

In a piecewise-constant terrain model, each pixel contributes \(r_i\cos b_i\), where \(b_i\) is the smallest absolute depth angle inside its footprint. A sphere illustrates the cost of projecting only the pixel centres. The footprint containing \(\beta=0\) gives exactly \(R\), while the nearest centre at depth angle \(\delta\) gives \(R\cos\delta\). Grazetrace interpolates between adjacent elevation nodes and searches each traversed patch.

For a cylindrical grid the cell crossings have closed forms. Write \(q=a\cos\beta+b\sin\beta\) in lunar coordinates. Each longitude edge at \(\lambda\) lies in the plane with normal \(n_\lambda=(-\sin\lambda,\cos\lambda,0)\), so a crossing obeys
\((a\cdot n_\lambda)\cos\beta+(b\cdot n_\lambda)\sin\beta=0\).
Each latitude edge at \(\phi\) obeys \(a_z\cos\beta+b_z\sin\beta=\sin\phi\).
Sort the angles inside the depth band together with its endpoints and zero. Each resulting interval lies in one interpolation patch. Adjacent patches share both nodes of their common edge, so either side gives the same height at the crossing. [LOLA gridded shape and registration](https://ode.rsl.wustl.edu/moon/pagehelp/Content/Missions_Instruments/LRO/LOLA/GDR/GDRDEM.htm)

### Bilinear terrain

The global cylindrical preview wraps the interpolation nodes periodically in longitude. Each pole uses the mean height of its nearest latitude ring. In the half-cell polar cap the longitude variation tapers to zero at the pole. Centre meridians and centre parallels split a depth ray into bilinear patches. For patch slope bounds in metres per radian, divide the longitude derivative by the smallest sine of colatitude in the patch. In a cap use the sine at its outer ring, since the longitude variation decreases linearly in angular distance to the pole. The unit-sphere meridian has unit speed in these angular units.

Each adjusted polar DEM stores gridded heights. Treat the four neighbouring pixel centres as elevation nodes and interpolate in native map metres. Each interpolated value is a convex combination of those four heights. This continuous reconstruction reproduces a planar slope and removes vertical pixel walls. It assigns each bin’s representative height to its centre. Averaging the reconstructed surface over that footprint can give a different height. Use the accompanying effective-resolution and height-error products to judge whether a feature is supported by observations. [PGDA product definition](https://pgda.gsfc.nasa.gov/products/90)

For hemisphere \(k=+1\) north or \(-1\) south, the stereographic coordinates are \((X,Y)=2R(q_y,-kq_x)/(1+kq_z)\), with \(R=1\,737\,400\) m. A column through \(e=X/(2R)\) lies in the plane \(q_y-ke q_z=e\). For a row use \(-kq_x\) and \(e=Y/(2R)\). Intersect the depth meridian with these planes. The height at its tangent gives the lower bound \(r(q(0))\). Adopt an outer radius of 1,750 km, above the published lunar high point, to delimit the contributing depth band. Each contributing patch requires four valid neighbours. [LROC high-point measurement](https://lroc.im-ldi.com/images/249)

For a polar raster, first intersect the meridian with the boundaries of blocks of 32 × 32 native patches. A block with largest node height \(H_B\) can contribute at most \((R+H_B)\cos\beta_*\), where \(\beta_*\) is the interval angle nearest zero. The height at each interval midpoint gives an attained projected radius. Discard a block interval only when its upper bound falls below an attained radius. This reduces native patch visits while preserving possible winners, including peaks between the coarse samples.

Within one patch, projected height can peak between crossings. For an angular interval of width \(w\) and midpoint \(m\), let \(H\) be the highest corner and \(G\) a slope bound. Bound each partial derivative by the larger absolute slope on the two parallel edges, then combine the two bounds in quadrature. Stereographic projection has speed \(2R/(1+kq_z)\) along a unit great circle. Throughout a band of half-width \(b\), a speed bound is \(V=2R/(1+kq_z(0)-b)\) when the denominator is positive. Its largest projected radius is at most

\[
 [R+\min(H,h(m)+GVw/2)]\cos\beta_* .
\]

Midpoint evaluations give attained radii. Bisect intervals whose upper bounds exceed the largest attained value by more than 0.25 m. At termination the returned value lies within 0.25 m of the maximum of the reconstructed surface, up to floating-point rounding. This controls numerical maximisation; DEM error, subpixel relief and time sampling enter separately.

For Cartesian triangular facets, the farthest intersection of a radial ray with a projected triangle lies on an edge. Stream adjacent rows, project their triangle edges, and keep the farthest valid edge intersection at each angle. For a finite angular bin, accumulate a lower bound from verified contributions spanning the entire bin and an upper bound from every possible contributor anywhere in it. Inner and outer spherical caps around each pixel give inexpensive conservative footprint tests. A track below the lower bound is hidden and one above the upper bound is clear. Only the intervening range needs refinement.

If two radius reconstructions differ by at most \(\epsilon\) throughout the contributing sector, their envelopes differ by at most \(\epsilon\). Multiplication by \(\cos\beta\) and taking a maximum both preserve the uniform bound. A slope bound \(G\) and footprint diameter \(a\) bound the departure from a true area mean by \(Ga\). Real LOLA pixels combine binned and interpolated measurements. Their physical error needs independent evidence. Subpixel ridges can create real contacts absent from the model.

## Projected crests behind the skyline

The skyline stores height and signed depth from the same attained terrain sample. An exactly equal sampled height is assigned to the Earth-nearest contributor. The 0.25 m optimisation tolerance applies to projected radius. Two peaks within that height tolerance can be widely separated in depth, so a change of skyline colour can indicate an exchange of nearly equal peaks. Each colour extends halfway to the neighbouring time samples. This convention preserves sudden depth changes without implying intermediate terrain or a measured switch time.

At reception time \(t\), the stellar ray and lunar centre define a plane. Its orthonormal basis consists of the radial sky-plane direction \(n=p/|p|\) and the starward ray direction \(s\). A terrain point on the facing limb meridian has position \(q=R(t,\beta)(n\cos\beta+s\sin\beta)\) relative to the centre. Projecting on \(n\) and subtracting the ray coordinate gives \(H(t,\beta)=R(t,\beta)\cos\beta-|p(t)|\), with both distances in metres. A local maximum in depth gives an apparent crest. The global maximum gives the opaque boundary. A foreground hill can hide a lower crest even while both appear in this terrain diagram. Distinct depths can also project to the same height and time. Only crossings of the opaque boundary change the visibility of a point star.

On a smooth cut the stationary condition is \(H_\beta=R_\beta\cos\beta-R\sin\beta=0\). Thus \(R_\beta=R\tan\beta\) at the apparent crest. Even a sphere of constant radius has a single apparent crest at tangency. Negative \(H_{\beta\beta}\) suffices for a strict maximum. A rising-to-falling slope also identifies a flat-topped maximum or a corner where the derivative jumps at a DEM patch boundary.

The continuous line follows the calculated upper envelope on its time grid. The colour layer samples the bilinear DEM independently on an evenly spaced depth grid. For plot floor \(f\), the outer sphere bounds the required half-angle by \(\arccos[(\min_t |p(t)|+f)/R_{\rm outer}]\). Each local maximum in a cut has a **prominence**: moving away on both sides until encountering higher terrain or the cut boundary, find the minimum on each side and subtract the higher of these two minima from the peak. Split the cut at missing terrain. This gives a prominence within the covered segment. The display selects interior peaks by prominence in metres, independent of the plot limits. [Peak prominence definition](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.peak_prominences.html)

The second projection coordinate is the signed depth \(z=q\cdot s=R\sin\beta=(H+|p|)\tan\beta\). Zero is the plane through the lunar centre perpendicular to the ray. Each interior crest keeps its sampled time, height and signed depth, including when two ridges project to the same position. A flat crest contributes its Earthward endpoint. The skyline and interior crest markers share one symmetric colour scale based on the samples in view, rounded outward to the next 10 km. The depth scale runs from Earthward blue through neutral grey at zero to starward red at constant relative luminance. At either extreme the chromatic direction of the corresponding coolwarm endpoint extends to the sRGB gamut boundary. [Matplotlib diverging colormaps](https://matplotlib.org/stable/users/explain/colors/colormaps.html#diverging)


### Mapping the stellar ray onto lunar terrain

Let \(u\) be the body-fixed unit vector to a terrain point and \(r(u)\) its radius. With fixed campaign scan direction \(a_0\) and starward direction \(s_0\), its map position is \(X=R_0 u\cdot a_0,\ Y=R_0 u\cdot s_0\). Its physical depth in a station cut is \(z=r(u)u\cdot s(t)\). Thus \(Y-z=(R_0-r)u\cdot s_0+r\,u\cdot[s_0-s(t)]\). Relief and the change of sightline both contribute. The upper time tick at \(t\) sits at \(X_0(t)=R_0 n(t)\cdot a_0\), the map coordinate of the instantaneous zero-depth direction. A timestamp applies to its entire meridian; \(X_0(t)\) identifies one point on it.

For a station in the December 2026 Berlin graze, sampling the winning crests at 0.25 s across the five-minute scan gives depths from −107 to +103 km. The map and physical depths differ by up to 0.27 km. Reading a crest's time from its horizontal map position gives errors up to 0.119 s. The map scale suffices to locate a ridge; use the timeline or contact table for precision timing.

The orthographic map uses along-scan and starward kilometres. At its centre a unit tangent displacement \(v\) changes latitude by \(v\cdot N/R_0\) and longitude by \(v\cdot E/(R_0\cos\phi)\) radians per kilometre, where \(N,E\) are local lunar north and east. Both components generally vary along either plot axis. At the Berlin origin the latitude and longitude derivatives per 100 km are approximately (+3.09°, +4.66°) along scan and (−1.16°, +12.38°) starward. Constant-latitude and constant-longitude curves would form a graticule across the image. Independent secondary axis labels would describe only a chosen slice. The labelled map origin provides the geographic reference for planning.

For one instrument and reception time let \(p>0\) be the ray's impact distance, \(n\) the radial unit vector and \(s\) the starward unit vector in the lunar DEM frame. A point on the ray is \(p n+z s\). Its radial footprint on a lunar map has direction \(u=n\cos\beta+s\sin\beta\), with \(z=p\tan\beta\). The ray radius there is \(p/\cos\beta\). Hence the set of occupied depths is exactly \(B=\{\beta:R(u)\cos\beta\ge p\}\) in the adopted radial DEM. A sphere of radius \(R_0>p\) gives endpoints \(\pm\arccos(p/R_0)\), coinciding at zero when \(p=R_0\).

Each occupied depth interval has an Earthward edge (blue) and a starward edge (red). The map shows every crossing bracketed by adjacent known samples. Only a transition between an empty and an occupied cut changes stellar visibility. At a tangency the two edges coincide.

The map samples each meridian at up to 60 m spacing in depth and interpolates its crossings linearly in angle. Successive meridians target the same spacing along the scan. Each stroke spans one time cell at its sampled depth angle. The black stroke locates the maximum projected height, even during a bright interval. A dashed connector at the shared time-cell boundary shows the change between consecutive winning depths. The winner can switch ridges while both sets of edges persist; the exact switch time lies between the samples. The contact markers use the station solver’s crest at the contact epoch.

## From the shadow plane to the ground

Let \(e,n,u\) be the site's local east, north and geodetic up unit vectors in celestial axes. At fixed ray direction, epoch and atmospheric displacement, a horizontal displacement \(\delta g=(\delta E,\delta N)^T\) and instrument height change \(\delta h\) give

\[
 \delta p=J\delta g+(P_s u)\,\delta h,\qquad J=P_s[e,n].
\]

Writing \(w=(s\cdot e,s\cdot n)^T\) gives \(J^TJ=I-ww^T\). The horizontal direction perpendicular to the stellar azimuth projects at full scale, the direction along the azimuth at \(|s\cdot u|=|\sin a|\), where \(a\) is the geometric stellar altitude. Ground distances along the latter direction are increasingly sensitive to shadow error near the horizon.

To hold \(p\) fixed, a site's total displacement must be parallel to \(s\). Raising the instrument by \(\delta h\) therefore requires the horizontal compensation
\(\delta g=\delta h\,w/(s\cdot u)\). For a raised instrument this points **toward the star** and has magnitude \(\delta h\cot a\) above the horizon. For ground height \(h(g)\), the derivative becomes \(J+(P_s u)\nabla h^T\). The height in the station vector is ellipsoidal. A German DHHN2016 normal height converts as \(h=H^N+\zeta\) before adding instrument height. [BKG height conversion](https://gibs.bkg.bund.de/geoid/gserlaeuter_g.php)

## Regional scouting map

The dashed line is the smooth grazing limit at the reference ellipsoidal height. For each tick epoch \(T\), solve \(|p(g,T)|=R_0\) and \(p(g,T)\cdot\partial_t p(g,T)=0\) for the site's longitude and latitude. A centred four-second chord estimates the velocity for a stationary Earth-fixed instrument. Newton updates use both ground coordinates. The displayed length sums consecutive ground segments over the chosen regional time window. The UTC labels give the local epoch of minimum separation.

At seven locations along that line, calculate a full terrain profile over the local observing window. On each transect, take the widest connected range meeting the station-placement crossing threshold. Interpolate the two offset boundaries in metres along the track, then displace along the local ground normal. This shaded strip guides road scouting. The direct station timelines give contact counts at chosen sites, including sites between adjacent sampled transects. A site at a different height can see a different sequence.

## The distance–time diagram

For a ground transect \(g(x)\), the shaded set is \(\mathcal D=\{(x,t):p(t,g(x))\in S(t)\}\). In a fixed sky basis, a locally affine track has \(p=p_0+jx+v(t-t_0)\), where \(j\) is its spatial derivative and \(v\) its time derivative. For a frozen silhouette and invertible \(A=[j,v]\), the inverse map \(A^{-1}(z-p_0)\), \(z\in S\), gives the diagram directly. A ground transect perpendicular to the swept path and a transect projecting radially onto the lunar edge can have different bearings because of \(J\).

For the suggested array define \(F(g)=\min_t |p(g,t)|-R_0\). At a smooth interior minimum \(t_0\), the time derivative vanishes, so the horizontal gradient of \(F\) is \(J^T\hat p\), evaluated at \(t_0\). The unit vector along this gradient crosses the smooth ground limit at right angles and maximises the first-order change in \(F\) per metre walked. The optimum concerns cross-track coverage at equal instrument height. The observer chooses actual sites for road access and the desired contact sequences.

Use lunar axis angle \(\alpha\) to carry a reference skyline across the transect. Let \(t\) be the time the reference site scans a particular angle and \(\rho=|p|\) its ray radius. A site displaced by \(x\) reaches that angle at \(t+\tau x\). Differentiating at the reference site gives

\[
\tau=-\frac{\partial_x\alpha}{\partial_t\alpha},\qquad
K=\partial_x\rho+\tau\,\partial_t\rho,\qquad
x\simeq\frac{L(t,\alpha)-\rho}{K}.
\]

The boundary point \((t+\tau x,x)\) is first order in displacement and assumes a common skyline at matched angle. More generally the denominator is \(K-(\partial_x+\tau\partial_t)L\), with the derivative taken along constant \(\alpha\). The placement estimate neglects this viewing-dependent derivative. For a reversing scan or poorly conditioned matched-angle scale it uses a fixed-time radial estimate. The curve counts crossings on the constant-height transect. Each station marker uses its actual aperture and observing window.

Sharing assumes the body-fixed viewing direction changes little at matched angles. A small in-plane tilt \(\delta\theta\) changes a crest's projected height by approximately its ray depth times \(\delta\theta\) (0.48 m for 100 km at one arcsecond). A tilt across the meridian also samples adjacent terrain. For a simple contact, an edge error \(\delta L\) shifts time by approximately \(\delta L/|d(\rho-L)/dt|\) in magnitude. Near a clearance extremum the same error can create or remove a pair. Evaluate station-specific terrain for final timings and for sites outside the shared angular coverage.

The transect export uses ground offset for both the distance–time diagram and its count curve. In the selected station's limb plot the vertical coordinate is projected height. Write \(H_0(t)=L_0(t)-\rho_0(t)\). Its count panel gives the crossings of \(H_0(t)=h\) for constant trial height \(h\) within the plotted scan. A tangency is a boundary between count levels. At a matching axis angle, station \(i\) scans at time \(t_i\) and its ray lies at \(h_i(t)=\rho_i(t_i)-\rho_0(t)\). The actual contact equation is \(H_0(t)-h_i(t)+[L_i(t_i)-L_0(t)]=0\). Thus a station's count can differ from a horizontal-cut count through both ray-height variation and a change of silhouette. The dashed cuts show the first effect on their common angular coverage; the station labels use both effects over each station’s own window.

### Angular coordinates on the station profile

The field plot shows terrain above the reference stellar ray in physical kilometres. In the ray's radial section a terrain point at depth angle β has transverse height **H = r(β) cos β − |p|** above the ray. The plot takes the maximum over depth. Positive height places the ray inside the silhouette; zero gives a geometric contact. The DEM supplies the radial surface elevation, while this observable measures transverse separation from the light path.

For interchange, normalized angular height is the same physical height divided by a fixed reference distance of 384,400 km: one normalized arcsecond represents 1,863.62 m. The campaign records that convention in `profile_reference_distance_km`. A physical plot needs no angular conversion. Mean-distance angular units also appear in lunar graze reductions. [Sōma & Kato, reduction constants](https://www.nao.ac.jp/contents/about-naoj/reports/publications-naoj/6-4-1.pdf)

For a **geometric apparent angle** in that section, place the eye on the effective stellar chord at the station. For each candidate point evaluate \(\operatorname{atan2}(H,L(t)+z)\), with \(L(t)\) the station-to-centre-plane range along the chord and \(z=r(\beta)\sin\beta\) positive starward. Take the maximum **after** perspective projection for an apparent outline. Two competing ridges can switch order. Since all ranges are positive, the sign of the maximum and its zero crossings agree with the metric test for the same rays and terrain. A full sky image requires the two-dimensional perspective contour. The existing campaign field `height_arcsec_per_km` describes only the centre-plane small-angle scale at closest approach. A 200 km crest depth at 400,000 km changes the point's scale by 0.05%. Physical calculations use their relevant distances, and imported angles retain the convention of their source. [Conversion sheet](profile-conventions.md)

Let \(n=B^T p/|p|\) be the radial direction in the DEM frame, \(s_b=B^Ts\) the starward unit vector and \(k\) lunar north. In the plane perpendicular to \(s_b\), projected north \(k-(k\cdot s_b)s_b\) and east \(k\times s_b\) have equal lengths. The lunar axis angle is therefore \(\alpha=\operatorname{atan2}(n\cdot(k\times s_b),n\cdot k)\). Unwrap along each station's track. On a monotone scan equal angle intervals have equal width on the limb plot. For a reversing reference scan the profile follows reception time. The timeline always uses each station’s own reception UTC.

At reception time \(t_i\), station \(i\) samples limb angle \(\alpha_i(t_i)\).
Aligning that contact with the selected station’s skyline assigns it the scan
coordinate \(t_0(\alpha_i(t_i))\), wherever the selected scan has a unique
inverse. Its predicted UTC still comes from station \(i\)’s own clearance root.
On the lunar terrain map, the time ticks locate the selected ray at zero depth.
Points on the same ray can have different projected horizontal coordinates.

## Contact timing and observed topography

For a straight pass with constant transverse speed \(v\), \(b_i(t)=\sqrt{b_0^2+v^2(t-t_*)^2}\). The curvature of a stellar track plotted above the reference sphere is therefore present even for uniform motion. In sphere coordinates each contact lies at \((\alpha_i(t_c), b_i(t_c)-R_0)\), using the root \(t_c\) of that station's clearance. At matched angle, subtracting \(b_0(t_0)-R_0\) from both skyline and tracks gives the selected-ray plot and preserves their vertical separation. Each contact tick uses its own station’s root. Only the selected station’s skyline is drawn. A crossing of another track with this skyline predicts a contact only to the extent that the two projected edges agree there. In the observed comparison, each residual uses the station’s own edge at the reported UTC.

The shared skyline note compares each other station's predicted contact height with the selected skyline interpolated at the same axis angle. It reports the largest absolute difference within their common coverage. This measures agreement at the sampled contacts and includes interpolation in the plotted tracks and skyline. A bound between contacts would require comparing the two envelopes throughout the common scan.

For instrument i, centre the sampling window on its own closest approach. Solve for intervals in local elapsed seconds, then add the site's centre epoch minus the common chart epoch. This translation preserves every contact in UTC when the active site changes. A negative clearance at a window endpoint marks an interval continuing beyond the sampled range. Its displayed duration is a lower bound.

The active station's relief trace is \(-C(g_i,t)=L(t,\alpha_i)-|p_i|\) in shadow-plane metres. A peak above zero puts the stellar ray inside the terrain envelope. Both skyline panels use the same vertical distance per kilometre. The moving ray samples a changing position angle. Its trace contains both topography and smooth track curvature. Compressing the geographic footprint along the track by a factor \(f\) would move a point a distance \((1-f)d\) from its correct location for along-track displacement \(d\) from the anchor. Such a drawing needs schematic axes of its own.

Write signed clearance \(C(t,x)\) positive outside the body. A simple root with \(C_t<0\) is a disappearance, one with \(C_t>0\) a reappearance. Window-edge visibility handles clipped intervals. At regular roots

\[
 \delta t=-\delta C/C_t,\qquad
 \sigma_t^2\simeq C_q\Sigma_q C_q^T/C_t^2,\qquad
 dt/dx=-C_x/C_t .
\]

The last derivative describes what neighbouring station lines add: when the same feature can be associated across stations, their timing differences constrain its local projected slope. A common stellar error moves station predictions together. Station position, instrument timebase and exposure also affect the precision of a measured limb point.

At a smooth grazing minimum \(C=C_t=0\), \(C_{tt}>0\), \(C_x\ne0\). The leading clearance is \(C_x\delta x+\tfrac12 C_{tt}\delta t^2\). On the hidden side the pair separation is \(2\sqrt{-2C_x\delta x/C_{tt}}\). At its limit the two contacts merge into a touch. A local maximum gives the corresponding visible flash. Terrain steps and ridge switches require one-sided classification. A temporal sample grid can skip either member or a whole pair. Exclusion of roots over a smooth interval of half-width \(h\) follows if \(|C(t_{\rm mid})|>h\sup|C_t|\), with model and interpolation errors included in the margin. A nominal time grid gives a sequence for its interpolant.

The coarse diagnostic grid is a subset of the station grid. Away from exact zeros, every coarse dark run retains a dark sample, and the intervening bright samples persist. Equal run counts therefore permit ordered endpoint comparisons. An excursion between fine samples can still escape both grids.

## Characteristic scales and validation

At \(D=384{,}400\) km and \(R=1{,}737.4\) km:

| Contribution | Illustrative scale | Numerical consequence |
|---|---|---|
| Light travel | \(D/c=1.28\) s. Lunar rotation over this interval moves an equatorial point about 6 m. | Evaluate the body centre and orientation at passage time. Earth orbital translation matters when reception and passage epochs differ. |
| Five minutes of motion | Lunar orbit roughly 300 km, Earth rotation near Berlin 85 km, lunar rotation up to 1.4 km of surface travel. | Update state and orientation across the event. A bounded acceleration \(A\) limits tangent extrapolation error to \(A\Delta t^2/2\). Sphere rotation leaves its outline invariant. |
| Astrometry | 1 mas subtends 1.86 m in the shadow plane. | Propagate proper motion, parallax and covariance. Compare common offsets with the station baseline. |
| Wave optics and detector | \(F=\sqrt{\lambda D/2}\simeq10\) m at \(0.55\,\mu\mathrm m\). Source diameter \(\theta\) adds scale \(D\theta\). | At a regular locally straight edge, diffraction time is of order \(F/\lvert v_\perp\rvert\). Exposure, cadence and clock delay enter the observing model. [Lunar-limb diffraction](https://www.aanda.org/articles/aa/pdf/2012/02/aa18476-11.pdf) |

Check the chain at its boundaries: a sphere has the same radius at every meridian, a chord through its disk has two contacts, a tangent has one touch, and changing the shadow-plane basis preserves both. A single high pixel tests angular support. Two competing ridges test depth selection. Recomputing a chosen site's track tests the transect approximation. An independent ephemeris tests the absolute frame and epoch. Historical observed sequences test the combined physical model. Timing precision for a particular campaign depends on these checks and on the uncertainty of its actual inputs.

## Illumination and the recorded signal

**Illumination.** At closest approach the spherical illuminated fraction is \((1+\hat u_{\rm Sun}\cdot\hat u_{\rm observer})/2\), using directions from the Moon. At each sampled skyline winner, the centre-relative position is \(q=L n+zs\), where \(L\) is the projected radius, \(n\) its outward direction and \(z\) the signed ray depth. The solar centre has elevation \(a=\arcsin(\hat q\cdot\widehat{S-q})\) above local level. The prediction JSON records the range over the sampled skyline. A change of winning ridge can change this angle abruptly. At the smooth-surface terminator the Sun's centre is at zero, and its disk spans about half a degree. Direct light on a real slope also depends on the terrain horizon toward the Sun. Glare in the camera depends on pointing, optics, passband and sky. Disk fraction and local solar elevation answer different acquisition questions. [USNO lunar phase](https://aa.usno.navy.mil/faq/moon_phases)

**Visible face and cast shadows.** At a given time and plotted height, traverse the sampled depth meridian from Earth toward the star. The first crossing of that height is the visible surface. Searching the running maximum gives this first crossing even if several valleys and ridges project onto the same pixel. Interpolate the depth angle across that segment and evaluate its DEM radius. Missing foreground samples whose outer-radius bound reaches the pixel make the result unknown.

From that surface point \(q\) trace toward the solar centre along unit direction \(d\). At distance \(l>0\) the ray is blocked wherever \(r(\widehat{q+ld})>|q+ld|\). Leaving the outer bounding sphere finishes the ray. Launch samples resolve the local slope before regular steps of at most 30 m. The face image samples up to 193 times and 64 heights; the skyline samples the profile time grid separately. A narrow shadow can fall between samples. Gold marks solar-centre visibility, grey marks incomplete coverage. The finite solar disc produces a penumbra, and scattered light can illuminate a geometrically shadowed face. This overlay describes direct sunlight at the terrain resolution. [LOLA polar illumination and horizon modelling](https://pgda.gsfc.nasa.gov/products/69)

**Diffraction.** At a locally straight opaque edge use signed perpendicular distance \(x\), positive on the clear side. For a monochromatic point source the normalized intensity is \(I=[(1/2+C(u))^2+(1/2+S(u))^2]/2\), with Fresnel integrals evaluated at \(u=x/F\) and \(F=\sqrt{\lambda D/2}\). The geometric contact has one quarter of the unobstructed intensity. For a polar outline \(r=L(\alpha)\), radial clearance converts locally to normal distance by the factor \([1+(L'/L)^2]^{-1/2}\). At a regular crossing the fringe timescale is \(F/|\dot x|\). A tangency requires the curved trajectory. A ridge switch, another nearby edge or curvature on the Fresnel scale can require propagation from the two-dimensional projected aperture. Independently applying a straight-edge fringe to every D and R can give a fictitious intervening plateau. [Richichi & Glindemann, irregular lunar limbs](https://www.aanda.org/articles/aa/pdf/2012/02/aa18476-11.pdf)

The same-angle point on the skyline is one candidate for the nearest edge. Its radial separation therefore bounds the shortest projected distance from above, even at a ridge switch. The contact table marks a complete bright or dark interval when its largest sampled radial separation is below one Fresnel length at 550 nm. A clipped interval supplies only a lower bound on that maximum. A larger radial separation can still lie close to a steep edge.

**Stellar structure and motion.** At mean lunar distance a 1 mas diameter spans 1.86 m and a diameter of about 5.5 mas spans one visible-light Fresnel length. Compare a sourced angular diameter with \(F/D\) and the projected exposure smear \(|\dot x|t_{\rm exp}/D\). For a double star project each component's epoch separation on the local edge normal. The two intensities add with their passband fluxes. A large separation can move the second track to a different ridge and calls for its own geometric prediction. A photocentre orbit alone supplies neither the two luminous tracks nor their flux ratio. Gaia non-single-star solutions and published double-star measurements can flag targets during event preparation. RUWE measures astrometric fit quality and catalogue selection limits the completeness of a multiplicity check. [Gaia input selection](https://gea.esac.esa.int/archive/documentation/GDR3/Data_analysis/chap_cu4nss/sec_cu4nss_intro/ssec_cu4nss_intro_inputfiltering.html) · [Gaia NSS caveats](https://gea.esac.esa.int/archive/documentation/GDR3/Data_analysis/chap_cu4nss/sec_cu4nss_combined/sec_cu4nss_combined_caveat.html)

For a flagged pair, WDS gives component identifiers, measured epochs, separations and position angles. An orbit from ORB6 can supply an event-epoch prediction. For a stellar disk, JMDC distinguishes measured uniform-disk and limb-darkened diameters. Use the observing band and preserve the measurement uncertainty. [Washington Double Star Catalog](https://crf.usno.navy.mil/wdstext) · [ORB6](https://crf.usno.navy.mil/wds-orb6) · [JMDC](https://cdsarc.cds.unistra.fr/viz-bin/ReadMe/II/345?format=html)

The planner propagates catalogue space motion to the event epoch and recomputes observer parallax at each sample. Holding the stellar barycentric position over a five-minute scan introduces angular drift \(|\mu|\,300\,\mathrm{s}\). Berlin's proper motion is about 50 mas/year, giving 0.00048 mas over the scan, or about 0.9 mm at lunar range. Catalogue propagation over the decade since the reference epoch matters. Riedel lists the target at magnitude 7.4 and reports no known companion. A component orbit or measured diameter would need its own provenance. [VdS event 9](https://journal.sternfreunde.de/html/j99.html)

### Glare, detection and angular resolution

For observer and Sun vectors \(O,S\) from the lunar centre, the terminator on a smooth sphere of radius \(R\) satisfies \(q\cdot S=R^2\). Its visible arc satisfies \(q\cdot O\ge R^2\). The report gives the minimum apparent angular separation from the apparent limb at the graze position angle to this illuminated region, including arc endpoints. A sunlit tangent has zero gap. Published graze predictions also report **cusp angle**, measured around the limb from a cusp to the graze point. The glare estimate uses the shortest angular distance on the sky. [RASNZ guide to graze predictions](https://www.occultations.org.nz/graze/grazplan.htm)

For visual magnitude \(X\), local lunar surface brightness \(\mu_V\) in mag arcsec⁻² and Gaussian stellar image FWHM \(s\) in arcseconds, the ratio of bright-surface intensity to stellar peak intensity is \(1.133s^2 10^{0.4(X-\mu_V)}\). At distance \(g\) from the bright region multiply by the local fraction of scattered lunar light. For a uniform bright half-plane and a Gaussian PSF this fraction is \(\tfrac12\operatorname{erfc}[g/(\sqrt2\sigma)]\), with \(\sigma=s/2.355\). Arcminute-scale wings require measured atmospheric and instrumental scatter. A lunar-edge exposure with the intended optics, filter and camera gives a background profile in electrons per extraction aperture. Combine it with source counts and read noise at the intended exposure to estimate the detectable drop per frame. [Wide-angle PSF measurement](https://doi.org/10.3847/1538-4357/ac32c6)

The characteristic angular diffraction scale of an occultation is \(F/L=\sqrt{\lambda/(2L)}\). At 550 nm it is about 5.5 mas at mean lunar distance. The integration width along the edge normal is \(|v_\perp|t_\mathrm{exp}/L\). The collecting pupil also averages the shadow over its physical diameter. A fitted fringe displacement, projected binary separation and stellar diameter are different measured quantities with different uncertainties. Lunar occultation light curves have yielded stellar diameters at the milliarcsecond scale. [VLT lunar occultations](https://doi.org/10.1051/0004-6361/201015325)

## Aperture positioning sensitivity

Let \(x=(E,N,U)\) be the displacement of the aperture from its planned position, in local east, north and ellipsoidal up metres. At a regular contact the signed timing gradient is \(g=-\nabla_x C/C_t\) in seconds per metre. Evaluate the spatial derivative at fixed reception time using the station's terrain clearance. Moving a station can shift the ray both across and along the limb. The exported skyline speed relative to the ray (`radial_rate_m_s`) is \(-C_t\), positive at disappearance. The local edge orientation supplies the spatial projection.

Given an aperture-position covariance \(\Sigma_x\), the timing variance for one contact is \(g^\mathsf{T}\Sigma_x g\). For duration use \(g_R-g_D\) because both contacts share the same position error. For an isotropic horizontal fix with horizontal RMS \(h=\sqrt{\sigma_E^2+\sigma_N^2}\), vertical standard deviation \(v\), and independent vertical error, \(\Sigma_x=\operatorname{diag}(h^2/2,h^2/2,v^2)\). Receiver confidence radii require their stated confidence convention. HDOP and VDOP scale a ranging-error model and are dimensionless. [ESA positioning error definitions](https://gssc.esa.int/navipedia/index.php/Positioning_Error)

For planning, a one-metre displacement is a sensitivity scenario. A measured fix, antenna-to-aperture offset and height datum support a station-specific error estimate. At ridge switches or where plausible displacements change the contact count, compare the displaced contact sequences. An individual timing standard deviation presumes an identifiable crossing.

The field sheet holds the adopted coordinates fixed for the prediction. For a planning scale at closest approach, it separately moves the aperture one metre east, north and up at the same reception UTC and projects each change in ray position onto the nominal outward and clockwise axes. Multiply each response by the contemplated signed ground displacement in metres and add the components. The outward component can be compared with the signed interval extreme. A clockwise component can also change clearance on a sloping skyline. These local coefficients describe the ray geometry; confidence in the station survey and the ground-to-aperture offset comes from the observer.

The Earth orientation note uses the errors published for the UTC day of closest approach. UT1 error in seconds maps to east–west aperture displacement through Earth's angular speed times distance from the rotation axis. The two polar-motion components use their respective terrestrial rotation axes. These are daily source uncertainties. Temporal interpolation and a contact's local crossing geometry are separate operations. [Astropy IERS tables](https://docs.astropy.org/en/stable/utils/iers.html)

## Uncertainty on the stellar cut

The chart subtracts the nominal ray radius from the lunar envelope. Stellar astrometry moves the horizontal cut in this chart. Use the five catalogue parameters in the order RA* (eastward tangent displacement), Dec, parallax, proper motion in RA*, proper motion in Dec. Event fields `astrometry_errors` and `astrometry_correlations` carry the five standard errors (mas and mas/yr) and the upper triangle of their correlation matrix in row order. The Berlin inputs come from Gaia DR3 source 3599492076508072704. [Gaia archive column definitions](https://gea.esac.esa.int/archive/documentation/GDR3/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html)

To first order, propagate angular position by adding elapsed years times proper motion and subtracting the observer's projected barycentric position in au times parallax. Multiply by the station–Moon separation along the ray to obtain a shadow-plane displacement. This short-baseline differential uses a fixed catalogue tangent basis and neglects perspective acceleration in the uncertainty propagation. The nominal stellar position uses full space motion.

Write the displacement as radial and tangential components \(a,b\), with corresponding nominal ray velocities \(v_r,v_t\). The displaced ray samples the neighbouring profile time \(t+\tau\), where \(\tau=b/v_t\). Its height above the zero cut at that abscissa is \(y=a-v_r\tau\). The Star note gives the largest marginal standard deviations of \(y\) and \(\tau\) over the scan. The local translation assumes a stationary limb over the small equivalent time shift. The condition fails if tangential motion stalls. The implementation then omits this estimate.

For plotted relief \(H(t)\), the contact equation is \(H(t+\tau)=y\). Thus its reception-time displacement is \(y/H'-\tau\). Both terms use the same five catalogue modes, formed from the symmetric square root of the correlation matrix and the individual errors. Subtract the D response from the R response **before** taking a norm for duration. Saved predictions include the two signed mode vectors per pair (`stellar_contact_modes_s`), so station differences can use the same arithmetic. A contact response is exported only when the linear relief agrees to 25% on both flanks over three vertical-error timing scales or one sample, whichever is larger. This is a local linearity check. A disappearing contact pair calls for a different description.

**Reading the field sheet.** Contact times are reception seconds from the stated UTC origin. Durations use unrounded endpoints. Both columns show three decimal places, including trailing zeros. The prediction details give the largest stellar-catalogue contribution to ray height (1σ) over the scan once. The numerical export preserves the signed timing responses and full precision for reduction.

Read each uncertainty in its source convention (for example 1σ, RMS or 90% linear error). The field sheet generally gives uncertainties and sensitivity estimates to two significant digits. Spatial shifts are in metres with a named direction and baseline; the limb plot uses kilometres. Contact-time residuals are observed minus calculated in seconds. A signed shift, a search tolerance and a sampled interval extreme each describe a different quantity from an uncertainty.

For signed clearance \(C\), peak penetration in a dark interval is \(-\min C\). Peak clearance in the bright gap from reappearance to the next disappearance is \(\max C\). Both are positive distances in shadow-plane metres and both extrema occur at sample times of the linear interpolant. An outward uniform skyline shift equal to the peak clearance closes the gap. The lunar map marks the terrain point attaining the skyline at the selected time. An open circle therefore locates the ridge below the clear ray. Equal sampled extrema use the earliest time.

Physical terrain uncertainty belongs on the upper lunar outline. NASA supplies a height-error grid, but ridge selection takes a maximum over spatially correlated heights. A calibrated terrain ribbon requires a joint error model across contributing patches. [NASA adjusted polar products](https://pgda.gsfc.nasa.gov/products/90)

For projected clearance \(C(t)\) and outward skyline shift \(h\), the displaced contact solves \(C(t)=h\). The infinitesimal response at a simple crossing is \(dt/dh=1/C'(t)\). To obtain a finite timing scale, evaluate the attaining crest at the contact epoch. Its projected radius \(\rho\) and signed depth \(z\) give \(\cos\beta=\rho/\sqrt{\rho^2+z^2}\). Read the containing native cell's radial height RMS \(e\) and solve \(C(t)=\pm e\cos\beta\) on the adjacent monotone portions of the sampled clearance curve. The prediction records the larger absolute shift in seconds for each matched contact. The footer gives their range across the array. A turn before either level is reached flags a possible change in contact count. The window boundary limits estimates near the start and end.

Barker et al. fit RMS height errors from simulated DEMs as a function of effective resolution, separately for each pixel scale. The reference is the true **pixel-average** height. An unresolved summit can rise above that average. The timing calculation assumes a locally coherent displacement of the nominal crest. Competing ridges can exchange dominance. A terrain uncertainty for duration would require the joint errors of the disappearance and reappearance crests. [Barker et al. (2023), §3](https://doi.org/10.3847/PSJ/acf3e1)

## Pressure and correlated timing shifts

Scouting and station predictions use a standard exponential pressure profile, $P(h)=1013.25\exp(-h/8400)$ hPa for aperture height $h$ in metres. A historical plan can supply an absolute pressure reading at a known height. Its ratio to standard pressure at that height scales the column for the array.

The nominal shadow uses the incoming ray's atmospheric displacement at each aperture and epoch. The first-order spherical model integrates the first moment of curvature along the vacuum ray for exponential refractivity with an 8.4 km scale height and a sea-level integrated refractivity of 2.3 m. The displacement points toward the projected local zenith. At Berlin D the standard column moves the ray 9.2 m at closest approach, including 5.0 m radially inward. A pressure perturbation scales this displacement to first order at fixed profile shape. The reported telescope pointing uses airless coordinates.

To reproduce the displacement above the horizon, take unit vectors $u$ toward geodetic zenith and $s$ toward the star along the vacuum ray. Write $\mu=u\cdot s>0$ and measure distance $l$ from the aperture along that ray. The model uses $R=6\,371\,000$ m, $H=8400$ m and $r(l)=\sqrt{R^2+2R\mu l+l^2}$. The refractivity column is $C=(2.3\,\mathrm{m})P_{\rm site}/P_0$ with $P_0=1013.25$ hPa. Add the following transverse displacement to the vacuum ray intercept.

$$
\Delta\boldsymbol{x}=(u-\mu s)\frac{CR}{H^2}
\int_0^\infty \frac{l}{r(l)}\exp\!\left[-\frac{r(l)-R}{H}\right]\,dl .
$$

Grazetrace integrates in the variable $(r-R)/H$ with 12-point Gauss–Laguerre quadrature. It applies zero displacement for $\mu\leq 0$.

For dry hydrostatic air, optical refractivity at fixed wavelength is approximately proportional to mass density, \(n-1=K_\lambda\rho\). With \(dP=-\rho g\,dh\), the refractivity column above the aperture is \(K_\lambda P_{\rm site}/g\) to leading order. Absolute station pressure measures this column directly. Surface temperature mainly redistributes the same mass in height. Curvature makes the distribution matter at low elevation. [Labriji et al., pressure, temperature and wavelength dependence](https://arxiv.org/html/2203.03459)

The catalogue position, space motion and their covariance belong to the star. Their projection at lunar range belongs to the event. Treat regional pressure departures over a short graze as a common column perturbation when studying sensitivity. Each station projects that column using its own elevation, zenith and ray direction. Terrain elevation errors are shared where stations sample the same lunar terrain. The resulting timing shifts depend on each crossing's normal and speed. Likewise, wavelength and lunar distance set a common approximate Fresnel length, while each contact has its own crossing time. Near tangency, vary the shared inputs and recompute the contact sequence.

In the plane-stratified limit, Snell's law gives horizontal advance per unit height \(\sin z/\sqrt{n^2-\sin^2 z}\) at vacuum zenith distance \(z\). The first-order horizontal shortfall is \(\tan z\sec^2 z\int(n-1)\,dh\). Project this length perpendicular to the stellar ray to obtain its intercept displacement. The spherical calculation accounts for Earth's curvature near the horizon.
