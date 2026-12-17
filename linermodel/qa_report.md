# NOVEXIS Hydro-Shed liner -- QA report

## Design-intent checklist

| # | Design intent | Status | Evidence |
|---|---|---|---|
| 1 | Channels parallel to flow (never across it) | **PASS** | channel-centre drift 0.0000 mm over y=350..5600 (0.00000 deg); channel-floor depth varies 0.00e+00 mm along y |
| 2 | Channels widen toward the tailgate (50 -> 70 mm); no upward-facing shoulder along a channel | **PASS** | w 50.0 -> 70.0 mm (ratio 1.400; measured 50.73 mm at y=350, 69.99 mm at y=L; 0.105 deg/side); channel floors/walls never rise along +y (max dD/dy 0.0e+00; lands beyond fade-in 0.0e+00) |
| 3 | cos^2 profiles everywhere: no sharp internal corners | **PASS** | max slope jump between 0.01 mm samples 3.93e-03 rad (C1 everywhere); min radius of curvature 2.5 mm (dome_cross) |
| 4 | Lands crowned so water sheds into the channels | **PASS** | crown height 2.500 mm on all 19 inner lands, monotonic fall to channel edges; max crown slope 14.67 deg |
| 5 | Streamlined domes on lands (~29 % land between seams, ~23 % whole floor, W/H = 4) | **PASS** | 964 domes; coverage 24.3 % of land between seams, 20.9 % of all inner land, 7.96 % of floor; W/H = 20.00/5.000 = 3.999; footprint >= 5.1 mm from channel edges, >= 19.405 mm from suture edges |
| 6 | UHMWPE 25 mm working face bolted straight onto the existing AR tray (no carrier) | **PASS** | UHMWPE 25 mm, no carrier (T_BACK floor/side/front = 0/0/0); min UHMWPE 11.0 mm under channels (row 4), 15.0 under wall grooves, 17.0 under headboard channels; saves 513 kg vs a 6 mm AR carrier |
| 7 | R150 coves on every internal edge/corner | **PASS** | R = 150 mm on floor/wall, floor/headboard and 3-D corner (roll); max \|D\| on coves and cove borders 0.0e+00 mm |
| 8 | Wall grooves descend to tailgate; headboard channels feed floor channel heads | **PASS** | groove descent 12.000 deg toward +y (fit residual 0.001 mm); 20 headboard channels, max offset to floor channel centres 0.0015 mm, width 49.99 <= 50.00 mm |
| 9 | Modular panels (< 1.5 m), bone-suture seams, 8 mm PU-sealed gap, each row SEAM_STEP lower | **PASS** | gap 7.995..8.000 mm on 3 suture seams; interlock 2(Rh-g/2)=44 > 2(n+g/2)=36 mm; theta0 26.523 deg; min radius centreline/edges 12.0/8.0 mm; rows 1350/1400/1400/1300 mm long (nominal), panel width <= 1000 mm; row step 1.00 mm down per row |
| 10 | Fasteners only on land crowns under flush plugs (plug replaces a dome); channels open at tailgate | **PASS** | 104 plugs (90 floor, 0 wall, 14 head); min plug-edge clearance 3.1 mm (channels/domes/seams/edges); on crown within 0.000 mm; domes+plugs = dome lattice: True; channel depth at y=L 10.000 mm (open) |

## Key numbers (analytic)

| Quantity | Value | Unit |
|---|---|---|
| Channel wall max slope @ y=350 | 31.77 | deg |
| Channel wall max slope @ y=L | 24.17 | deg |
| Channel width front -> rear | 50.0 -> 70.0 | mm |
| Channel width taper ratio | 1.4 | - |
| Channel open-area fraction (footprint) | 0.6 | - |
| Channel open-area fraction (D < -0.01 mm) | 0.5865 | - |
| Land crown max slope | 14.67 | deg |
| Dome count | 964 | - |
| Dome W/H (measured) | 3.999 | - |
| Dome coverage of land between seams (dome lands) | 24.32 | % |
| Dome coverage of all inner lands | 20.93 | % |
| Dome coverage of floor | 7.955 | % |
| Min UHMWPE under floor channels | 11 | mm |
| Min UHMWPE under wall grooves | 15 | mm |
| Min UHMWPE under headboard channels | 17 | mm |
| Wall groove descent angle | 12 | deg |
| Suture seam gap (min..max) | 7.9951 .. 8.0 | mm |
| Interlock: male head vs female throat | 44.0 > 36.0 | mm |
| Interlocking angle theta0 | 26.52 | deg |
| Fastener count | 104 | - |
| Fastener min clearance | 3.147 | mm |
| Analytic liner mass (UHMWPE / steel / PU / total) | 452.0 / 0.0 / 11.4 / 463.4 | kg |
| Liner mass / carry-back per cycle (0.4 t) | 1.159 | - |

## Suture seams

| Seam y | Min gap | Max gap | Edge-centreline | y range | Max seg | Up side ok |
|---|---|---|---|---|---|---|
| 1500.0 | 7.995 | 8 | 3.998, 4 | 1429, 1571 | 1.993 | yes |
| 2900.0 | 7.995 | 8 | 3.998, 4 | 2829, 2971 | 1.993 | yes |
| 4300.0 | 7.995 | 8 | 3.998, 4 | 4229, 4371 | 1.993 | yes |

Interlock metrics:

| Metric | Value |
|---|---|
| theta0_deg | 26.52 |
| theta0_definition | Malik et al. 2017: angle by which the circular head arc extends below its equator (line through the head centre normal to the pull-out direction y) on each side (head arc = 180 + 2*theta0 deg) = inclination of the contact flank vs. the pull-out axis at the head/neck junction; offset-invariant. |
| theta0_target_deg | 25 |
| neck_style | dovetail |
| flank_lean_deg | 26.52 |
| flank_len | 17.92 |
| theta0_straight_neck_deg | 39.97 |
| theta0_dovetail_deg | 26.52 |
| amplitude_for_theta0_30_dovetail | 42.97 |
| amplitude_for_theta0_25_dovetail | 46.16 |
| amplitude_for_theta0_30_straight | 56.78 |
| n_tabs_full_seam | 36 |
| n_tabs_floor | 20 |
| n_tabs_per_side_strip | 8 |
| n_tabs_per_floor_panel | 10 |
| tab_centres_range | -1750, 1750 |
| head_r | 26 |
| neck_half | 14 |
| amplitude | 45 |
| base_fillet_r | 12 |
| neck_blend_r | 12 |
| head_sweep_deg | 233 |
| undercut_per_side | 12 |
| engagement_per_side | 4 |
| male_head_width | 44 |
| female_throat_width | 36 |
| male_throat_width | 20 |
| tab_height | 71 |
| tab_reach_with_gap | 75 |
| tab_envelope_half | 30 |
| straight_clearance_at_clip_lines | 20 |
| min_radius_mm | 12 |
| min_radius_centerline | 12 |
| min_radius_down | 8 |
| min_radius_up | 8 |
| min_radius_polyline_centerline | 12 |
| min_radius_polyline_down | 8 |
| min_radius_polyline_up | 8 |
| gap_nominal | 8 |
| gap_analytic | 8 |
| gap_measured_polyline | 7.995 |
| centerline_length_full_seam | 8753 |
| tortuosity | 2.321 |
| sealant_area_per_seam_mm2 | 7.003e+04 |
| sealant_volume_per_seam_l | 1.751 |
| max_segment_centerline | 1.993 |
| max_segment_edges | 1.993 |
| n_points_edge_full_seam | 5954 |

## Fastener clearances (plug edge, mm)

| To | Min clearance |
|---|---|
| channel_edge_mm | 3.147 |
| dome_footprint_mm | 28 |
| longitudinal_seam_mm | 184 |
| front_seam_mm | 234 |
| tailgate_edge_mm | 68 |
| suture_seam_mm | 32.34 |
| head_channel_edge_mm | 13 |
| head_side_edge_mm | 84 |
| head_bottom_seam_mm | 234 |
| head_top_edge_mm | 138 |

## All analytic values

### channels

| Key | Value |
|---|---|
| y_fade_end.y | 350 |
| y_fade_end.width_fn_mm | 50.73 |
| y_fade_end.width_measured_mm_min | 50.73 |
| y_fade_end.width_measured_mm_max | 50.73 |
| y_fade_end.depth_mm_min | 10 |
| y_fade_end.depth_mm_max | 10 |
| y_fade_end.wall_max_slope_deg | 31.77 |
| y_fade_end.wall_max_slope_deg_analytic | 31.77 |
| y_fade_end.centre_offset_mm_max | 0 |
| y_tailgate.y | 5600 |
| y_tailgate.width_fn_mm | 70 |
| y_tailgate.width_measured_mm_min | 69.99 |
| y_tailgate.width_measured_mm_max | 69.99 |
| y_tailgate.depth_mm_min | 10 |
| y_tailgate.depth_mm_max | 10 |
| y_tailgate.wall_max_slope_deg | 24.17 |
| y_tailgate.wall_max_slope_deg_analytic | 24.17 |
| y_tailgate.centre_offset_mm_max | 0 |
| width_front_mm | 50 |
| width_rear_mm | 70 |
| taper_ratio | 1.4 |
| taper_ratio_measured | 1.4 |
| wall_draft_deg_each_side | 0.1051 |
| width_monotonic_increasing | yes |
| width_vs_spec_linear_max_abs_mm | 0 |
| open_area_fraction_footprint | 0.6 |
| open_area_fraction_numeric_D<-0.01mm | 0.5865 |
| parallel_to_flow.centre_drift_mm_max | 0 |
| parallel_to_flow.centre_drift_angle_deg | 0 |
| parallel_to_flow.floor_depth_variation_along_y_mm | 0 |
| tailgate_runout.depth_at_y=L_min_mm | 10 |
| tailgate_runout.depth_at_y=L_max_mm | 10 |
| tailgate_runout.open | yes |
| no_upward_shoulder.channel_max_rise_per_mm_along_+y | 0 |
| no_upward_shoulder.land_max_rise_per_mm_along_+y_beyond_fade_in | 0 |
| no_upward_shoulder.crown_fade_in_max_slope_deg | 1.125 |
| no_upward_shoulder.ok | yes |
| no_upward_shoulder.domes_removed_with | features.dome_add |
| no_upward_shoulder.note | only rise: crowns ramping in over the first FLOOR_FADE_IN mm (gentle, outside the channels) |

### crowns

| Key | Value |
|---|---|
| y_fade_end.y | 350 |
| y_fade_end.land_width_mm | 49.27 |
| y_fade_end.crown_height_mm_min | 2.5 |
| y_fade_end.crown_height_mm_max | 2.5 |
| y_fade_end.crown_max_slope_deg | 9.058 |
| y_fade_end.crown_max_slope_deg_analytic | 9.058 |
| y_fade_end.non_monotonic_samples | 0 |
| y_fade_end.outer_strip_max_abs_D_mm | 0 |
| y_tailgate.y | 5600 |
| y_tailgate.land_width_mm | 30 |
| y_tailgate.crown_height_mm_min | 2.5 |
| y_tailgate.crown_height_mm_max | 2.5 |
| y_tailgate.crown_max_slope_deg | 14.67 |
| y_tailgate.crown_max_slope_deg_analytic | 14.67 |
| y_tailgate.non_monotonic_samples | 0 |
| y_tailgate.outer_strip_max_abs_D_mm | 0 |
| crowned_ok | yes |
| crown_max_slope_deg | 14.67 |

### domes

| Key | Value |
|---|---|
| count | 964 |
| lattice_sites_spec_rules | 1054 |
| floor_plug_sites | 90 |
| domes_plus_plugs_vs_lattice_max_mismatch_mm | 0 |
| domes_plus_plugs_equal_lattice | yes |
| plug_site_to_nearest_dome_centre_mm_min | 80 |
| centre_off_land_crown_mm_max | 0 |
| lands_with_domes | 18 |
| skipped_lands | 9 |
| y_range | 400, 5520 |
| seam_y_clearance_of_centres_min_mm | 100 |
| dome_term_source | features.dome_add |
| dome_add_vs_spec_formula_max_abs_mm | 0 |
| dome_area_mm2 | 867118 |
| dome_area_analytic_r2<1_mm2 | 908549 |
| inner_land_area_mm2 | 4142000 |
| floor_area_mm2 | 10900000 |
| coverage_pct_of_inner_land | 20.93 |
| coverage_pct_of_floor | 7.955 |
| coverage_grid_mm | 0.5 |
| peak_dome_term_mm | 4.993 |
| coverage_pct_local_dome_lands_y=1600..2800 | 24.32 |
| coverage_pct_local | 24.32 |
| measured_width_mm | 20 |
| measured_height_mm | 5 |
| measured_length_mm | 59.99 |
| width_height_ratio | 3.999 |
| width_height_ratio_spec | 4 |
| nose_tail | 20, 40 |
| footprint_clearance_to_channel_edge_mm_min | 5.147 |
| domes_straddling_longitudinal_seams.-1000.0 | 0 |
| domes_straddling_longitudinal_seams.0.0 | 0 |
| domes_straddling_longitudinal_seams.1000.0 | 0 |
| footprint_clearance_to_suture_edge_mm_min | 19.41 |

### thickness

| Key | Value |
|---|---|
| floor_min_D_mm | -10 |
| floor_max_D_mm | 7.5 |
| per_row.row1.y_range | 150, 1575 |
| per_row.row1.row_offset_mm | -1 |
| per_row.row1.uhmwpe_min_under_channels_mm | 14 |
| per_row.row1.uhmwpe_min_under_wall_grooves_mm | 18 |
| per_row.row2.y_range | 1425, 2975 |
| per_row.row2.row_offset_mm | -2 |
| per_row.row2.uhmwpe_min_under_channels_mm | 13 |
| per_row.row2.uhmwpe_min_under_wall_grooves_mm | 17 |
| per_row.row3.y_range | 2825, 4375 |
| per_row.row3.row_offset_mm | -3 |
| per_row.row3.uhmwpe_min_under_channels_mm | 12 |
| per_row.row3.uhmwpe_min_under_wall_grooves_mm | 16 |
| per_row.row4.y_range | 4225, 5600 |
| per_row.row4.row_offset_mm | -4 |
| per_row.row4.uhmwpe_min_under_channels_mm | 11 |
| per_row.row4.uhmwpe_min_under_wall_grooves_mm | 15 |
| uhmwpe_min_under_channels_mm | 11 |
| uhmwpe_min_under_channels_spec_mm | 11 |
| uhmwpe_min_under_wall_grooves_mm | 15 |
| uhmwpe_min_under_wall_grooves_spec_mm | 15 |
| head_min_D_mm | -8 |
| uhmwpe_min_under_headboard_grooves_mm | 17 |
| uhmwpe_min_under_headboard_grooves_spec_mm | 17 |
| uhmwpe_min_overall_mm | 11 |
| seam_step_mm | 1 |
| steel_carrier_floor_mm | 0 |
| max_feature_height_floor_mm | 7.5 |
| note | thickness = T_FACE + D - SEAM_STEP*r (back face fixed on the tray, working face stepped down per row) |

### wall_grooves

| Key | Value |
|---|---|
| groove_spacing_along_z_mm | 122.7 |
| groove_pitch_perpendicular_mm | 120 |
| track_y_range | 1000, 1800 |
| dz_dy | -0.2126 |
| descent_angle_deg | 12 |
| descends_toward_tailgate | yes |
| spec_angle_deg | 12 |
| fit_residual_mm_max | 0.00073 |
| depth_mm | 6 |
| width_perpendicular_mm | 37.88 |

### headboard

| Key | Value |
|---|---|
| channel_count_at_z500 | 20 |
| max_offset_to_floor_channel_centres_mm | 0.001528 |
| width_measured_mm | 49.99 |
| depth_mm | 8 |
| floor_channel_width_at_head_mm | 50 |
| D_at_z=R_max_abs_mm | 0 |

### continuity

| Key | Value |
|---|---|
| floor_y=L.max_slope_jump_rad | 0.000548 |
| floor_y=L.min_radius_of_curvature_mm | 18.24 |
| floor_y_fade_end.max_slope_jump_rad | 0.000767 |
| floor_y_fade_end.min_radius_of_curvature_mm | 13.04 |
| dome_cross.max_slope_jump_rad | 0.003929 |
| dome_cross.min_radius_of_curvature_mm | 2.545 |
| channel_fade_in_along_y.max_slope_jump_rad | 1.2e-05 |
| wall_z_line.max_slope_jump_rad | 0.000708 |
| wall_z_line.min_radius_of_curvature_mm | 14.12 |
| head_x_line.max_slope_jump_rad | 0.000632 |
| head_x_line.min_radius_of_curvature_mm | 15.83 |
| head_z_line.max_slope_jump_rad | 6.2e-05 |
| worst_slope_jump_rad | 0.003929 |
| min_radius_of_curvature_mm | 2.545 |
| coves.main_cove_band_max_abs_D_mm | 0 |
| coves.floor_edge_\|s\|=X_FLAT_max_abs_D_mm | 0 |
| coves.wall_bottom_z=R_max_abs_D_mm | 0 |
| coves.floor_front_y=Y_FLOOR0_max_abs_D_mm | 0 |
| coves.roll_max_abs_D_mm | 0 |
| coves.head_bottom_z=R_max_abs_D_mm | 0 |
| cove_radius_mm | 150 |
| cove_arc_length_check | 0 |

### feature_fidelity

| Key | Value |
|---|---|
| floor_disp_vs_spec_formula_max_abs_mm | 0 |
| wall_disp_vs_spec_formula_max_abs_mm | 0 |
| head_disp_vs_spec_formula_max_abs_mm | 0 |
| main_disp_dispatch_max_abs_mm | 0 |
| note | spec formulas re-implemented independently in qa.py; ~1e-12 means features == spec |

### fasteners

| Key | Value |
|---|---|
| count_main | 90 |
| count_head | 14 |
| count_total | 104 |
| count_floor | 90 |
| count_wall | 0 |
| count_cove | 0 |
| floor_off_land_crown_mm_max | 0 |
| floor_lands_used | 1, 4, 7, 11, 14, 17 |
| floor_D_at_plug_centre_mm | 2.5, 2.5 |
| floor_D_under_plug_rim_mm | 0.2569, 2.5 |
| floor_y_pitch_median_mm | 400 |
| head_off_land_centre_mm_max | 0 |
| head_D_under_plug_rim_mm | 0, 0 |
| spec_rules.centre_to_Y_SEAMS_min_mm | 100 |
| spec_rules.FAST_SEAM_CLEAR | 70 |
| spec_rules.centre_to_floor_ends_min_mm | 80 |
| spec_rules.FAST_END_CLEAR | 40 |
| spec_rules.centre_to_s_seams_min_mm | 200 |
| spec_rules.FAST_S_CLEAR | 15 |
| spec_rules.head_z_values | 400, 650 |
| spec_rules.FAST_HEAD_Z | 400, 650 |
| spec_rules.ok | yes |
| floor_plugs_per_row.row1 | 18 |
| floor_plugs_per_row.row2 | 24 |
| floor_plugs_per_row.row3 | 24 |
| floor_plugs_per_row.row4 | 24 |
| clearance_min.channel_edge_mm | 3.147 |
| clearance_min.dome_footprint_mm | 28 |
| clearance_min.longitudinal_seam_mm | 184 |
| clearance_min.front_seam_mm | 234 |
| clearance_min.tailgate_edge_mm | 68 |
| clearance_min.suture_seam_mm | 32.34 |
| clearance_min.head_channel_edge_mm | 13 |
| clearance_min.head_side_edge_mm | 84 |
| clearance_min.head_bottom_seam_mm | 234 |
| clearance_min.head_top_edge_mm | 138 |
| min_clearance_mm | 3.147 |
| all_clear | yes |

### mass_estimate

| Key | Value |
|---|---|
| uhmwpe_volume_m3 | 0.4808 |
| steel_volume_m3 | 0 |
| sealant_volume_m3 | 0.00994 |
| feature_volume_m3.floor | -0.02562 |
| feature_volume_m3.walls | -0.005267 |
| feature_volume_m3.head | -0.00206 |
| feature_volume_m3.row_steps | -0.0511 |
| feature_volume_m3.seam_gaps | -0.009936 |
| seam_length_mm.transverse_suture | 2.626e+04 |
| seam_length_mm.longitudinal | 1.635e+04 |
| seam_length_mm.front_y=Y_FLOOR0 | 3771 |
| seam_length_mm.headboard | 3300 |
| uhmwpe_kg | 452 |
| steel_kg | 0 |
| sealant_pu_kg | 11.4 |
| total_kg | 463.4 |
| rho_pu | 1150 |
| carrier_saving_vs_6mm_AR_floor_kg | 513.4 |
| carryback_t_per_cycle | 0.4 |
| liner_mass_over_carryback_per_cycle | 1.159 |
| note | shell volumes exact for the U-section/roll/headboard; seam gaps as gap*T_FACE*length; plug recesses ignored |

## Mesh report (NOVEXIS_Liner)

| Summary | Value |
|---|---|
| all_watertight | yes |
| bbox_ok | yes |
| panels_complete | yes |
| seam_edge_pass | yes |
| seam_edge_max_error_mm | 0.0427 |
| seam_interior_pass | yes |
| seam_interior_max_error_mm | 0.1612 |
| plugs | 104 |
| plug_flush_max_mm | 0.05 |
| plug_flush_ok | yes |
| mass_total_kg | 462.6 |
| Objects | 143 |
| By role | {'panel': 18, 'plug': 104, 'seal': 21} |
| Panels found / expected | 18 / 18 |
| Panels missing | none |
| Panels whose slot 0 is not M_UHMWPE | none |
| Objects failing topology | 0 |
| All watertight | yes |

| Object | Role | Verts | Faces | Boundary | Non-manifold | Loose v | Degenerate | Bad winding | Closed shells | UHMWPE kg | Steel kg | PU kg | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| FLOOR_R1_L | panel | 121713 | 239954 | 0 | 0 | 0 | 0 | 0 | 1/1 | 27.66 | 0 | 0 | **OK** |
| FLOOR_R1_R | panel | 121706 | 239940 | 0 | 0 | 0 | 0 | 0 | 1/1 | 27.66 | 0 | 0 | **OK** |
| FLOOR_R2_L | panel | 136257 | 267862 | 0 | 0 | 0 | 0 | 0 | 1/1 | 26.72 | 0 | 0 | **OK** |
| FLOOR_R2_R | panel | 136260 | 267868 | 0 | 0 | 0 | 0 | 0 | 1/1 | 26.72 | 0 | 0 | **OK** |
| FLOOR_R3_L | panel | 136078 | 267504 | 0 | 0 | 0 | 0 | 0 | 1/1 | 25.02 | 0 | 0 | **OK** |
| FLOOR_R3_R | panel | 136081 | 267510 | 0 | 0 | 0 | 0 | 0 | 1/1 | 25.02 | 0 | 0 | **OK** |
| FLOOR_R4_L | panel | 120753 | 238080 | 0 | 0 | 0 | 0 | 0 | 1/1 | 21.8 | 0 | 0 | **OK** |
| FLOOR_R4_R | panel | 120753 | 238080 | 0 | 0 | 0 | 0 | 0 | 1/1 | 21.8 | 0 | 0 | **OK** |
| FRONT_COVE | panel | 20898 | 38004 | 0 | 0 | 0 | 0 | 0 | 1/1 | 20.91 | 0 | 0 | **OK** |
| FRONT_HEAD | panel | 89466 | 176286 | 0 | 0 | 0 | 0 | 0 | 1/1 | 28.3 | 0 | 0 | **OK** |
| SEAL_F_MAIN | seal | 18873 | 33964 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.43 | **OK** |
| SEAL_F_ROLL | seal | 7556 | 11330 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.466 | **OK** |
| SEAL_H_BOTTOM | seal | 4016 | 6020 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.23 | **OK** |
| SEAL_H_ROLL | seal | 6660 | 9986 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.366 | **OK** |
| SEAL_H_SIDE_L | seal | 1308 | 1958 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.074 | **OK** |
| SEAL_H_SIDE_R | seal | 1308 | 1958 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.074 | **OK** |
| SEAL_L_C_R1 | seal | 11114 | 20870 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.318 | **OK** |
| SEAL_L_C_R2 | seal | 11526 | 21644 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.319 | **OK** |
| SEAL_L_C_R3 | seal | 11526 | 21644 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.306 | **OK** |
| SEAL_L_C_R4 | seal | 10734 | 20156 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.273 | **OK** |
| SEAL_L_SL_R1 | seal | 11114 | 20870 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.303 | **OK** |
| SEAL_L_SL_R2 | seal | 11526 | 21644 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.301 | **OK** |
| SEAL_L_SL_R3 | seal | 11526 | 21644 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.288 | **OK** |
| SEAL_L_SL_R4 | seal | 10734 | 20156 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.256 | **OK** |
| SEAL_L_SR_R1 | seal | 11114 | 20870 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.303 | **OK** |
| SEAL_L_SR_R2 | seal | 11526 | 21644 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.301 | **OK** |
| SEAL_L_SR_R3 | seal | 11526 | 21644 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.288 | **OK** |
| SEAL_L_SR_R4 | seal | 10734 | 20156 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0.256 | **OK** |
| SEAL_T_R1R2 | seal | 85116 | 158312 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 1.8 | **OK** |
| SEAL_T_R2R3 | seal | 85296 | 158672 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 1.699 | **OK** |
| SEAL_T_R3R4 | seal | 85136 | 158352 | 0 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 1.595 | **OK** |
| SIDE_R1_L | panel | 81102 | 159070 | 0 | 0 | 0 | 0 | 0 | 1/1 | 26.57 | 0 | 0 | **OK** |
| SIDE_R1_R | panel | 81064 | 158994 | 0 | 0 | 0 | 0 | 0 | 1/1 | 26.58 | 0 | 0 | **OK** |
| SIDE_R2_L | panel | 89473 | 174858 | 0 | 0 | 0 | 0 | 0 | 1/1 | 26.29 | 0 | 0 | **OK** |
| SIDE_R2_R | panel | 89473 | 174858 | 0 | 0 | 0 | 0 | 0 | 1/1 | 26.27 | 0 | 0 | **OK** |
| SIDE_R3_L | panel | 89473 | 174858 | 0 | 0 | 0 | 0 | 0 | 1/1 | 25.13 | 0 | 0 | **OK** |
| SIDE_R3_R | panel | 89473 | 174858 | 0 | 0 | 0 | 0 | 0 | 1/1 | 25.14 | 0 | 0 | **OK** |
| SIDE_R4_L | panel | 78651 | 154214 | 0 | 0 | 0 | 0 | 0 | 1/1 | 22.4 | 0 | 0 | **OK** |
| SIDE_R4_R | panel | 78688 | 154288 | 0 | 0 | 0 | 0 | 0 | 1/1 | 22.4 | 0 | 0 | **OK** |
| PLUG_* (104 objects) | plug | 39416 | 73112 | 0 | 0 | 0 | 0 | 0 | 104/104 | 0.194 | 0 | 0 | **OK** |

Note: SEAL_* strips are checked individually (each must be closed/manifold); their mutual overlap at seam crossings is expected and not flagged; seal mass double-counts it.

### Bounding box vs spec

| Check | Value |
|---|---|
| min | -1175, -25, -25 |
| max | 1175, 5600, 800 |
| x_within_+-1175 | yes |
| y_within_[-25,5600] | yes |
| z_max_<=_800 | yes |
| ok | yes |

### Mass

| Quantity | Value |
|---|---|
| uhmwpe | 452.4 |
| steel | 0 |
| pu_sealant | 10.25 |
| total | 462.6 |
| plugs_excluded | 0.166 |
| unknown_material_volume_m3 | 0 |
| rho_pu | 1150 |
| carryback_t_per_cycle | 0.4 |
| liner_mass_over_carryback_per_cycle | 1.157 |
| note | closed shells only; plugs excluded (embedded in the panel volume) |

### Seam continuity, edge: step down a -> b sampled 1 mm inside each panel edge (expected SEAM_STEP x row change, tol 0.20 mm)

| Seam | Panel a | Panel b | Hits | Expected | Step down min/mean/max | Systematic err | p95 err | Max err | Dev a (field) | Dev b (field) | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Y1500 FLOOR_L | FLOOR_R1_L | FLOOR_R2_L | 237 | 1 | 0.9941, 1, 1.006 | 0 | 0.0055 | 0.0059 | 0.0042 | 0.0044 | PASS |
| Y1500 FLOOR_R | FLOOR_R1_R | FLOOR_R2_R | 237 | 1 | 0.9941, 1, 1.006 | 0.0001 | 0.0055 | 0.0059 | 0.0042 | 0.0044 | PASS |
| Y1500 SIDE_L | SIDE_R1_L | SIDE_R2_L | 198 | 1 | 0.9918, 1, 1.008 | 0 | 0.0048 | 0.0084 | 0.0058 | 0.0052 | PASS |
| Y1500 SIDE_R | SIDE_R1_R | SIDE_R2_R | 198 | 1 | 0.9921, 0.9999, 1.008 | 0.0001 | 0.006 | 0.0083 | 0.0058 | 0.0056 | PASS |
| Y2900 FLOOR_L | FLOOR_R2_L | FLOOR_R3_L | 237 | 1 | 0.9951, 1, 1.005 | 0.0001 | 0.0048 | 0.0049 | 0.005 | 0.005 | PASS |
| Y2900 FLOOR_R | FLOOR_R2_R | FLOOR_R3_R | 237 | 1 | 0.9951, 1, 1.005 | 0 | 0.0048 | 0.0049 | 0.005 | 0.0042 | PASS |
| Y2900 SIDE_L | SIDE_R2_L | SIDE_R3_L | 198 | 1 | 0.9923, 1, 1.008 | 0 | 0.0044 | 0.0078 | 0.0053 | 0.0058 | PASS |
| Y2900 SIDE_R | SIDE_R2_R | SIDE_R3_R | 198 | 1 | 0.9916, 1, 1.008 | 0.0001 | 0.0055 | 0.0085 | 0.0057 | 0.0055 | PASS |
| Y4300 FLOOR_L | FLOOR_R3_L | FLOOR_R4_L | 237 | 1 | 0.9965, 1, 1.004 | 0 | 0.0033 | 0.0035 | 0.0043 | 0.0042 | PASS |
| Y4300 FLOOR_R | FLOOR_R3_R | FLOOR_R4_R | 237 | 1 | 0.9965, 1, 1.004 | 0 | 0.0033 | 0.0035 | 0.0043 | 0.0043 | PASS |
| Y4300 SIDE_L | SIDE_R3_L | SIDE_R4_L | 198 | 1 | 0.9915, 0.9999, 1.006 | 0.0001 | 0.004 | 0.0085 | 0.0055 | 0.0052 | PASS |
| Y4300 SIDE_R | SIDE_R3_R | SIDE_R4_R | 198 | 1 | 0.9928, 1, 1.008 | 0.0003 | 0.0049 | 0.0084 | 0.0063 | 0.0054 | PASS |
| S0 row1 | FLOOR_R1_L | FLOOR_R1_R | 123 | 0 | -0.0001, -0, 0 | 0 | 0.0001 | 0.0001 | 0.0014 | 0.0014 | PASS |
| S-1000 row1 | SIDE_R1_L | FLOOR_R1_L | 123 | 0 | 0.0005, 0.0005, 0.0005 | 0.0005 | 0.0005 | 0.0005 | 0.0005 | 0 | PASS |
| S1000 row1 | FLOOR_R1_R | SIDE_R1_R | 123 | 0 | -0.0005, -0.0005, -0.0005 | 0.0005 | 0.0005 | 0.0005 | 0 | 0.0005 | PASS |
| S0 row2 | FLOOR_R2_L | FLOOR_R2_R | 128 | 0 | -0, -0, 0 | 0 | 0 | 0 | 0.0017 | 0.0017 | PASS |
| S-1000 row2 | SIDE_R2_L | FLOOR_R2_L | 128 | 0 | 0.0005, 0.0005, 0.0005 | 0.0005 | 0.0005 | 0.0005 | 0.0005 | 0 | PASS |
| S1000 row2 | FLOOR_R2_R | SIDE_R2_R | 128 | 0 | -0.0005, -0.0005, -0.0005 | 0.0005 | 0.0005 | 0.0005 | 0 | 0.0005 | PASS |
| S0 row3 | FLOOR_R3_L | FLOOR_R3_R | 128 | 0 | -0, -0, 0 | 0 | 0 | 0 | 0.0019 | 0.0019 | PASS |
| S-1000 row3 | SIDE_R3_L | FLOOR_R3_L | 128 | 0 | 0.0005, 0.0005, 0.0005 | 0.0005 | 0.0005 | 0.0005 | 0.0005 | 0 | PASS |
| S1000 row3 | FLOOR_R3_R | SIDE_R3_R | 128 | 0 | -0.0005, -0.0005, -0.0005 | 0.0005 | 0.0005 | 0.0005 | 0 | 0.0005 | PASS |
| S0 row4 | FLOOR_R4_L | FLOOR_R4_R | 118 | 0 | -0, -0, 0 | 0 | 0 | 0 | 0.002 | 0.002 | PASS |
| S-1000 row4 | SIDE_R4_L | FLOOR_R4_L | 118 | 0 | 0.0005, 0.0005, 0.0006 | 0.0005 | 0.0006 | 0.0006 | 0.0006 | 0 | PASS |
| S1000 row4 | FLOOR_R4_R | SIDE_R4_R | 118 | 0 | -0.0006, -0.0005, -0.0005 | 0.0005 | 0.0006 | 0.0006 | 0 | 0.0006 | PASS |
| Yfront FLOOR_L | FRONT_COVE | FLOOR_R1_L | 99 | 1 | 1.036, 1.036, 1.036 | 0.0357 | 0.0358 | 0.0358 | 0.0357 | 0.0001 | PASS |
| Yfront FLOOR_R | FRONT_COVE | FLOOR_R1_R | 99 | 1 | 1.036, 1.036, 1.036 | 0.0357 | 0.0358 | 0.0358 | 0.0357 | 0.0001 | PASS |
| Yfront SIDE_L | FRONT_COVE | SIDE_R1_L | 87 | 1 | 1.036, 1.038, 1.043 | 0.0375 | 0.0426 | 0.0427 | 0.0434 | 0.0009 | PASS |
| Yfront SIDE_R | FRONT_COVE | SIDE_R1_R | 87 | 1 | 1.036, 1.036, 1.037 | 0.036 | 0.0368 | 0.0369 | 0.0371 | 0.0004 | PASS |
| Head bottom | FRONT_HEAD | FRONT_COVE | 199 | 0 | -0.0381, -0.0363, -0.0356 | 0.0363 | 0.0381 | 0.0381 | 0.0024 | 0.0357 | PASS |
| Head side L | FRONT_HEAD | FRONT_COVE | 64 | 0 | -0.0357, -0.0356, -0.0287 | 0.0356 | 0.0357 | 0.0357 | 0 | 0.0357 | PASS |
| Head side R | FRONT_HEAD | FRONT_COVE | 64 | 0 | -0.0357, -0.0357, -0.0357 | 0.0357 | 0.0357 | 0.0357 | 0 | 0.0357 | PASS |

Dev a/b = deviation of each panel's mesh from its analytic working surface at the sample points (tessellation). Systematic err = |mean step - expected|.

### Seam continuity, interior: step down a -> b sampled 4 mm inside each panel edge (expected SEAM_STEP x row change, tol 0.20 mm)

| Seam | Panel a | Panel b | Hits | Expected | Step down min/mean/max | Systematic err | p95 err | Max err | Dev a (field) | Dev b (field) | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Y1500 FLOOR_L | FLOOR_R1_L | FLOOR_R2_L | 237 | 1 | 0.8676, 0.9995, 1.133 | 0.0005 | 0.1195 | 0.1334 | 0.1264 | 0.1277 | PASS |
| Y1500 FLOOR_R | FLOOR_R1_R | FLOOR_R2_R | 237 | 1 | 0.8676, 0.9978, 1.126 | 0.0022 | 0.1144 | 0.1324 | 0.1264 | 0.0925 | PASS |
| Y1500 SIDE_L | SIDE_R1_L | SIDE_R2_L | 198 | 1 | 0.8645, 1.001, 1.157 | 0.0012 | 0.0755 | 0.1569 | 0.0894 | 0.083 | PASS |
| Y1500 SIDE_R | SIDE_R1_R | SIDE_R2_R | 198 | 1 | 0.8388, 0.9971, 1.103 | 0.0029 | 0.0668 | 0.1612 | 0.0717 | 0.1048 | PASS |
| Y2900 FLOOR_L | FLOOR_R2_L | FLOOR_R3_L | 237 | 1 | 0.8782, 1, 1.113 | 0.0002 | 0.109 | 0.1218 | 0.0934 | 0.0985 | PASS |
| Y2900 FLOOR_R | FLOOR_R2_R | FLOOR_R3_R | 237 | 1 | 0.8782, 0.9991, 1.113 | 0.0009 | 0.1075 | 0.1218 | 0.0934 | 0.0985 | PASS |
| Y2900 SIDE_L | SIDE_R2_L | SIDE_R3_L | 198 | 1 | 0.8408, 0.9985, 1.082 | 0.0015 | 0.0549 | 0.1592 | 0.0949 | 0.081 | PASS |
| Y2900 SIDE_R | SIDE_R2_R | SIDE_R3_R | 198 | 1 | 0.8637, 0.9993, 1.145 | 0.0007 | 0.0645 | 0.145 | 0.1123 | 0.0936 | PASS |
| Y4300 FLOOR_L | FLOOR_R3_L | FLOOR_R4_L | 237 | 1 | 0.8666, 0.9997, 1.13 | 0.0003 | 0.1218 | 0.1334 | 0.095 | 0.0967 | PASS |
| Y4300 FLOOR_R | FLOOR_R3_R | FLOOR_R4_R | 237 | 1 | 0.8666, 0.9988, 1.13 | 0.0012 | 0.121 | 0.1334 | 0.095 | 0.0947 | PASS |
| Y4300 SIDE_L | SIDE_R3_L | SIDE_R4_L | 198 | 1 | 0.8624, 0.9996, 1.081 | 0.0004 | 0.0634 | 0.1376 | 0.0849 | 0.1153 | PASS |
| Y4300 SIDE_R | SIDE_R3_R | SIDE_R4_R | 198 | 1 | 0.8848, 1.002, 1.154 | 0.0024 | 0.0697 | 0.1543 | 0.0863 | 0.0922 | PASS |
| S0 row1 | FLOOR_R1_L | FLOOR_R1_R | 123 | 0 | 0, 0, 0 | 0 | 0 | 0 | 0.01 | 0.01 | PASS |
| S-1000 row1 | SIDE_R1_L | FLOOR_R1_L | 123 | 0 | 0.0038, 0.0147, 0.0259 | 0.0147 | 0.0259 | 0.0259 | 0.0259 | 0 | PASS |
| S1000 row1 | FLOOR_R1_R | SIDE_R1_R | 123 | 0 | -0.0259, -0.0147, -0.0038 | 0.0147 | 0.0259 | 0.0259 | 0 | 0.0259 | PASS |
| S0 row2 | FLOOR_R2_L | FLOOR_R2_R | 128 | 0 | 0, 0, 0 | 0 | 0 | 0 | 0.0096 | 0.0096 | PASS |
| S-1000 row2 | SIDE_R2_L | FLOOR_R2_L | 128 | 0 | 0.0038, 0.0149, 0.0261 | 0.0149 | 0.026 | 0.0261 | 0.0261 | 0 | PASS |
| S1000 row2 | FLOOR_R2_R | SIDE_R2_R | 128 | 0 | -0.0389, -0.015, -0.0038 | 0.015 | 0.026 | 0.0389 | 0 | 0.0389 | PASS |
| S0 row3 | FLOOR_R3_L | FLOOR_R3_R | 128 | 0 | 0, 0, 0 | 0 | 0 | 0 | 0.0078 | 0.0078 | PASS |
| S-1000 row3 | SIDE_R3_L | FLOOR_R3_L | 128 | 0 | 0.0038, 0.015, 0.0262 | 0.015 | 0.0262 | 0.0262 | 0.0262 | 0 | PASS |
| S1000 row3 | FLOOR_R3_R | SIDE_R3_R | 128 | 0 | -0.0392, -0.0151, -0.0038 | 0.0151 | 0.0262 | 0.0392 | 0 | 0.0392 | PASS |
| S0 row4 | FLOOR_R4_L | FLOOR_R4_R | 118 | 0 | 0, 0, 0 | 0 | 0 | 0 | 0.0085 | 0.0085 | PASS |
| S-1000 row4 | SIDE_R4_L | FLOOR_R4_L | 118 | 0 | 0.0039, 0.0151, 0.0264 | 0.0151 | 0.0264 | 0.0264 | 0.0264 | 0 | PASS |
| S1000 row4 | FLOOR_R4_R | SIDE_R4_R | 118 | 0 | -0.0394, -0.0152, -0.0039 | 0.0152 | 0.0264 | 0.0394 | 0 | 0.0394 | PASS |
| Yfront FLOOR_L | FRONT_COVE | FLOOR_R1_L | 99 | 1 | 1.102, 1.103, 1.103 | 0.1027 | 0.1031 | 0.1031 | 0.1028 | 0.0004 | PASS |
| Yfront FLOOR_R | FRONT_COVE | FLOOR_R1_R | 99 | 1 | 1.102, 1.103, 1.103 | 0.1027 | 0.1031 | 0.1031 | 0.1028 | 0.0004 | PASS |
| Yfront SIDE_L | FRONT_COVE | SIDE_R1_L | 87 | 1 | 1.102, 1.11, 1.13 | 0.1096 | 0.1301 | 0.1304 | 0.1312 | 0.0045 | PASS |
| Yfront SIDE_R | FRONT_COVE | SIDE_R1_R | 87 | 1 | 1.083, 1.102, 1.104 | 0.1023 | 0.1034 | 0.1036 | 0.1038 | 0.0211 | PASS |
| Head bottom | FRONT_HEAD | FRONT_COVE | 199 | 0 | -0.1033, -0.1028, -0.1019 | 0.1028 | 0.1033 | 0.1033 | 0.0008 | 0.1028 | PASS |
| Head side L | FRONT_HEAD | FRONT_COVE | 64 | 0 | -0.1028, -0.1024, -0.0804 | 0.1024 | 0.1028 | 0.1028 | 0 | 0.1028 | PASS |
| Head side R | FRONT_HEAD | FRONT_COVE | 64 | 0 | -0.1028, -0.1028, -0.1028 | 0.1028 | 0.1028 | 0.1028 | 0 | 0.1028 | PASS |

Dev a/b = deviation of each panel's mesh from its analytic working surface at the sample points (tessellation). Systematic err = |mean step - expected|.

### Plug flushness

| Key | Value |
|---|---|
| count | 104 |
| max_nearest_surface_dist_mm | 0.05 |
| max_abs_analytic_offset_mm | 0.05 |
| per_plug_note | 40 worst shown |

